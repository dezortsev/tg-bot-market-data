import {
  CheckHealthData,
  TelegramTestData,
  TelegramTestError,
  TelegramTestParams,
  TelegramWebhookData,
  TelegramWebhookError,
  TelegramWebhookParams,
  TgUpdate,
} from "./data-contracts";
import { ContentType, HttpClient, RequestParams } from "./http-client";

export class Brain<SecurityDataType = unknown> extends HttpClient<SecurityDataType> {
  /**
   * @description Check health of application. Returns 200 when OK, 500 when not.
   *
   * @name check_health
   * @summary Check Health
   * @request GET:/_healthz
   */
  check_health = (params: RequestParams = {}) =>
    this.request<CheckHealthData, any>({
      path: `/_healthz`,
      method: "GET",
      ...params,
    });

  /**
   * No description
   *
   * @tags dbtn/module:bot
   * @name telegram_webhook
   * @summary Telegram Webhook
   * @request POST:/routes/bot/telegram/webhook
   */
  telegram_webhook = (query: TelegramWebhookParams, data: TgUpdate, params: RequestParams = {}) =>
    this.request<TelegramWebhookData, TelegramWebhookError>({
      path: `/routes/bot/telegram/webhook`,
      method: "POST",
      query: query,
      body: data,
      type: ContentType.Json,
      ...params,
    });

  /**
   * No description
   *
   * @tags dbtn/module:bot
   * @name telegram_test
   * @summary Telegram Test
   * @request POST:/routes/bot/telegram/test
   */
  telegram_test = (query: TelegramTestParams, params: RequestParams = {}) =>
    this.request<TelegramTestData, TelegramTestError>({
      path: `/routes/bot/telegram/test`,
      method: "POST",
      query: query,
      ...params,
    });
}
