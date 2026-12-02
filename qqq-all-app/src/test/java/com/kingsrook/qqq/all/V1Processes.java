/*
 * Copyright 2026 Kingsrook, LLC
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at https://www.apache.org/licenses/LICENSE-2.0
 */
package com.kingsrook.qqq.all;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import org.json.JSONObject;

/**
 * Runs the demo's calculateOrderTotal process over the /qqq/v1 UI API (the legacy
 * unversioned /processes routes are off by default since QQQ 4.1.0-RC.40, #1152):
 * init stops at its input form, and the input step returns the total.
 */
final class V1Processes
{
   private V1Processes()
   {
   }

   /** The init response when it is not 200, else the input step's response. */
   static HttpResponse<String> calculateOrderTotal(HttpClient client, String baseUrl, String sessionId,
      int quantity, int unitPriceCents) throws Exception
   {
      HttpResponse<String> init = post(client, baseUrl + "/qqq/v1/processes/calculateOrderTotal/init", sessionId, "");
      if(init.statusCode() != 200)
      {
         return init;
      }
      String processUUID = new JSONObject(init.body()).getString("processUUID");
      String values = new JSONObject().put("quantity", quantity).put("unitPriceCents", unitPriceCents).toString();
      return post(client, baseUrl + "/qqq/v1/processes/calculateOrderTotal/" + processUUID + "/step/input", sessionId,
         "values=" + URLEncoder.encode(values, StandardCharsets.UTF_8));
   }

   private static HttpResponse<String> post(HttpClient client, String url, String sessionId, String form) throws Exception
   {
      HttpRequest.Builder request = HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(30))
         .header("Content-Type", "application/x-www-form-urlencoded")
         .POST(HttpRequest.BodyPublishers.ofString(form));
      if(sessionId != null)
      {
         request.header("Cookie", "sessionId=" + sessionId);
      }
      return client.send(request.build(), HttpResponse.BodyHandlers.ofString());
   }
}
