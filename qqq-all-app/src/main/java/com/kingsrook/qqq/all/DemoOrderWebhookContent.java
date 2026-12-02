/*
 * Copyright 2026 Kingsrook, LLC
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at https://www.apache.org/licenses/LICENSE-2.0
 */
package com.kingsrook.qqq.all;

import java.util.Map;
import com.kingsrook.qbits.webhooks.events.WebhookEvent;
import com.kingsrook.qbits.webhooks.registry.WebhookPayloadCustomizerInterface;
import com.kingsrook.qqq.backend.core.model.data.QRecord;

/** Shapes the demo order payload's data without requiring a separate public API definition. */
public class DemoOrderWebhookContent implements WebhookPayloadCustomizerInterface
{
   @Override
   public void customizeData(WebhookEvent event, QRecord subscription, Map<String, Object> data)
   {
      QRecord record = event.getRecord();
      data.clear();
      data.put("eventType", event.getEventTypeName());
      if(record != null)
      {
         data.put("orderNo", record.getValueString("orderNo"));
         data.put("orderId", record.getValueInteger("id"));
      }
   }
}
