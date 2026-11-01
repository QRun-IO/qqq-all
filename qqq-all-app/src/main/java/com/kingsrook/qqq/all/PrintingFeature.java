/*
 * Copyright 2026 Kingsrook, LLC
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at https://www.apache.org/licenses/LICENSE-2.0
 */
package com.kingsrook.qqq.all;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import com.kingsrook.qbits.printing.DriverDataSource;
import com.kingsrook.qbits.printing.PrintingQBitConfig;
import com.kingsrook.qbits.printing.PrintingQBitProducer;
import com.kingsrook.qbits.printing.PrintingRealtimeRoutes;
import com.kingsrook.qbits.printing.PrintingRecordProcesses;
import com.kingsrook.qbits.printing.PrintingService;
import com.kingsrook.qqq.backend.core.model.metadata.QInstance;
import com.kingsrook.qqq.backend.core.model.metadata.code.QCodeReference;
import com.kingsrook.qqq.middleware.javalin.QJavalinMetaData;
import com.kingsrook.qqq.middleware.javalin.QJavalinRouteProviderInterface;
import com.kingsrook.qqq.backend.module.rdbms.model.metadata.RDBMSBackendMetaData;
import io.javalin.config.JavalinConfig;

/*******************************************************************************
 ** The printing qbit in the enterprise profile ("printing" feature): print
 ** devices, printers and jobs on their own H2 file database under the data
 ** directory, the native printing extension (printing 2.0.0, realtime-v1) and
 ** its device WebSocket, and a Print action on person, order and customer
 ** records. A print agent (qqq-print-agent's virtual file printer for local
 ** testing) enrolls against it and pulls the jobs.
 **
 ** The printing tenant is QQQ_ALL_PRINTING_TENANT (default core:admin, the user
 ** id every enterprise mock session carries in its printing_tenant key).
 *******************************************************************************/
final class PrintingFeature
{
   static final String BACKEND = "printing";
   static final List<String> PRINTABLE_TABLES = List.of("person", "order", "customer");

   private static PrintingService service;

   private PrintingFeature()
   {
   }

   /*******************************************************************************
    ** One service per process: the instance is defined more than once at startup.
    *******************************************************************************/
   static synchronized PrintingService service() throws Exception
   {
      if(service == null)
      {
         Path directory = Path.of(System.getenv().getOrDefault("QQQ_ALL_DATA_DIR", "./data")).resolve("printing").toAbsolutePath();
         Files.createDirectories(directory);
         service = new PrintingService(new DriverDataSource(jdbcUrl(directory), "sa", ""), System.getenv().getOrDefault("QQQ_ALL_PRINTING_TENANT", "core:admin"));
         service.initialize();
      }
      return service;
   }

   static String jdbcUrl(Path directory)
   {
      return "jdbc:h2:file:" + directory.resolve("printing") + ";DB_CLOSE_DELAY=-1;DATABASE_TO_UPPER=FALSE";
   }

   /*******************************************************************************
    ** Add the qbit, its realtime route and the Print actions.
    *******************************************************************************/
   static void add(QInstance instance) throws Exception
   {
      PrintingService printing = service();
      Path directory = Path.of(System.getenv().getOrDefault("QQQ_ALL_DATA_DIR", "./data")).resolve("printing").toAbsolutePath();
      instance.addBackend(new RDBMSBackendMetaData().withName(BACKEND).withVendor("h2").withHostName("file")
         .withDatabaseName(directory.resolve("printing").toString()).withUsername("sa").withPassword("").withJdbcUrl(jdbcUrl(directory)));
      new PrintingQBitProducer().withConfig(new PrintingQBitConfig().withBackendName(BACKEND).withService(printing)
         .withSchedulerName("demoScheduler")).produce(instance, "printing");
      for(String table : PRINTABLE_TABLES)
      {
         if(instance.getTable(table) != null)
         {
            PrintingRecordProcesses.register(instance, table);
         }
      }
      QJavalinMetaData.ofOrWithNew(instance).withAdditionalRouteProviderReference(new QCodeReference(RealtimeRoutes.class));
   }

   /*******************************************************************************
    ** The device WebSocket (/qqq/v1/qbit/printing/device/realtime) on the same
    ** service as the qbit; loaded by the server from the code reference.
    *******************************************************************************/
   public static final class RealtimeRoutes implements QJavalinRouteProviderInterface
   {
      private final PrintingRealtimeRoutes routes;

      public RealtimeRoutes() throws Exception
      {
         routes = new PrintingRealtimeRoutes(service());
      }

      @Override
      public void setQInstance(QInstance qInstance)
      {
         routes.setQInstance(qInstance);
      }

      @Override
      public void acceptJavalinConfig(JavalinConfig config)
      {
         routes.acceptJavalinConfig(config);
      }
   }
}
