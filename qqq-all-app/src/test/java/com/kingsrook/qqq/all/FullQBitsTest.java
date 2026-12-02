/*
 * Copyright 2026 Kingsrook, LLC
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at https://www.apache.org/licenses/LICENSE-2.0
 */
package com.kingsrook.qqq.all;

import java.nio.file.Path;
import java.util.Set;
import java.util.stream.Collectors;
import com.kingsrook.qbits.quicksearch.QuickSearchQBitConfig;
import com.kingsrook.qbits.webhooks.metadata.WebhooksTables;
import com.kingsrook.qbits.webhooks.permissions.WebhooksPermissions;
import com.kingsrook.qbits.webhooks.processes.WebhooksProcesses;
import com.kingsrook.qqq.backend.core.actions.permissions.PermissionsHelper;
import com.kingsrook.qqq.backend.core.actions.permissions.TablePermissionSubType;
import com.kingsrook.qqq.backend.core.context.QContext;
import com.kingsrook.qqq.backend.core.exceptions.QPermissionDeniedException;
import com.kingsrook.qqq.backend.core.instances.QInstanceValidator;
import com.kingsrook.qqq.backend.core.model.actions.processes.RunProcessInput;
import com.kingsrook.qqq.backend.core.model.actions.tables.query.QueryInput;
import com.kingsrook.qqq.backend.core.model.actions.tables.update.UpdateInput;
import com.kingsrook.qqq.backend.core.model.metadata.QInstance;
import com.kingsrook.qqq.backend.core.model.metadata.fields.QFieldType;
import com.kingsrook.qqq.backend.module.rdbms.model.metadata.RDBMSTableBackendDetails;
import com.kingsrook.qqq.backend.core.model.metadata.permissions.PermissionLevel;
import com.kingsrook.qqq.backend.core.model.session.QSession;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class FullQBitsTest
{
   @TempDir Path dataDirectory;

   @Test
   void fullAddsCustomerSearchAndSftpImportToTheDemo() throws Exception
   {
      FullProfileSettings settings = FullProfileSettings.from(FullProfileTest.environment());
      QInstance instance = new FullProfileApplication(dataDirectory, settings).defineQInstance();
      new QInstanceValidator().validate(instance);

      Set<String> artifacts = instance.getQBits().values().stream()
         .map(qbit -> qbit.getArtifactId()).collect(Collectors.toSet());
      assertTrue(artifacts.containsAll(Set.of("quick-search", "user-role-permissions",
         "customizable-table-views", "standard-process-trace", "qbit-webhooks", "workflows",
         "qbit-geo-data", "sftp-data-integration")));
      assertNotNull(instance.getApp("quickSearchAdmin"));
      assertNotNull(instance.getProcess("quickSearchFullReindex"));
      assertNotNull(instance.getProcess("quickSearchReconcileIndex"));
      assertNotNull(instance.getProcess("SFTPImportFileSyncProcess"));
      assertNotNull(instance.getTable("SFTPImportSourceFileTable"));
      assertEquals("sftp", instance.getTable("SFTPImportSourceFileTable").getBackendName());
      assertEquals("scheduled_job", ((RDBMSTableBackendDetails) instance.getTable("scheduledJob")
         .getBackendDetails()).getTableName());
      assertEquals("create_date", instance.getTable("scheduledJob").getField("createDate").getBackendName());
      assertEquals(QFieldType.STRING, instance.getTable("processTrace").getField("userId").getType());
      assertTrue(DemoQBitData.postgresSchemaStatements(instance).stream()
         .anyMatch(sql -> sql.startsWith("CREATE TABLE IF NOT EXISTS \"scheduled_job\"")
            && sql.contains("\"create_date\" TIMESTAMP")));
      assertTrue(DemoQBitData.postgresSchemaStatements(instance).stream()
         .anyMatch(sql -> sql.startsWith("CREATE TABLE IF NOT EXISTS \"webhooks_subscription\"")
            && sql.contains("\"event_type_name\" VARCHAR(4000)")));
      assertFalse(DemoQBitData.postgresSchemaStatements(instance).stream()
         .anyMatch(sql -> sql.contains("\"user_session\"") || sql.contains("\"warehouse_customer\"")));
      for(String tableName : Set.of("scheduledJob", "scheduledJobParameter"))
      {
         assertEquals(PermissionLevel.READ_INSERT_EDIT_DELETE_PERMISSIONS,
            instance.getTable(tableName).getPermissionRules().getLevel(), tableName);
      }
      for(String tableName : Set.of(WebhooksTables.ENDPOINT, WebhooksTables.SUBSCRIPTION, WebhooksTables.DELIVERY,
         WebhooksTables.ATTEMPT, WebhooksTables.SECRET))
      {
         assertEquals("webhooks", instance.getTable(tableName).getPermissionRules().getPermissionBaseName(), tableName);
         assertNotNull(instance.getTable(tableName).getPermissionRules().getCustomPermissionChecker(), tableName);
      }
      QuickSearchQBitConfig search = (QuickSearchQBitConfig) instance.getQBits().values().stream()
         .filter(qbit -> "quick-search".equals(qbit.getArtifactId())).findFirst().orElseThrow().getConfig();
      assertEquals("customer", search.getSearchableTables().getFirst().getTableName());
      assertEquals(Set.of("name", "email"), search.getSearchableTables().getFirst().getFields().stream()
         .map(field -> field.getFieldName()).collect(Collectors.toSet()));
   }

   @Test
   void viewerPermissionsCannotChangeWebhookDestinationOrSendEvent() throws Exception
   {
      QInstance instance = new FullProfileApplication(dataDirectory,
         FullProfileSettings.from(FullProfileTest.environment())).defineQInstance();
      QSession viewer = new QSession().withPermissions(WebhooksPermissions.HAS_ACCESS, WebhooksPermissions.VIEW);
      QContext.init(instance, viewer);
      try
      {
         PermissionsHelper.checkTablePermissionThrowing(new QueryInput(WebhooksTables.ENDPOINT), TablePermissionSubType.READ);
         assertThrows(QPermissionDeniedException.class, () -> PermissionsHelper.checkTablePermissionThrowing(
            new UpdateInput(WebhooksTables.ENDPOINT), TablePermissionSubType.EDIT));
         assertThrows(QPermissionDeniedException.class, () -> PermissionsHelper.checkTablePermissionThrowing(
            new UpdateInput(WebhooksTables.SUBSCRIPTION), TablePermissionSubType.EDIT));
         assertThrows(QPermissionDeniedException.class,
            () -> PermissionsHelper.checkProcessPermissionThrowing(new RunProcessInput(), WebhooksProcesses.SEND_TEST));
      }
      finally
      {
         QContext.clear();
      }
   }

   @Test
   void adminPermissionsCanChangeWebhookDestinationAndSendEvent() throws Exception
   {
      QInstance instance = new FullProfileApplication(dataDirectory,
         FullProfileSettings.from(FullProfileTest.environment())).defineQInstance();
      QSession admin = new QSession().withPermissions(WebhooksPermissions.HAS_ACCESS, WebhooksPermissions.MANAGE);
      QContext.init(instance, admin);
      try
      {
         PermissionsHelper.checkTablePermissionThrowing(new UpdateInput(WebhooksTables.ENDPOINT), TablePermissionSubType.EDIT);
         PermissionsHelper.checkTablePermissionThrowing(new UpdateInput(WebhooksTables.SUBSCRIPTION), TablePermissionSubType.EDIT);
         PermissionsHelper.checkProcessPermissionThrowing(new RunProcessInput(), WebhooksProcesses.SEND_TEST);
      }
      finally
      {
         QContext.clear();
      }
   }
}
