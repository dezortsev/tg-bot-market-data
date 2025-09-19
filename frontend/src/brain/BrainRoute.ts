import { CheckHealthData, TelegramTestData, TelegramWebhookData, TgUpdate } from "./data-contracts";

export namespace Brain {
  /**
   * @description Check health of application. Returns 200 when OK, 500 when not.
   * @name check_health
   * @summary Check Health
   * @request GET:/_healthz
   */
  export namespace check_health {
    export type RequestParams = {};
    export type RequestQuery = {};
    export type RequestBody = never;
    export type RequestHeaders = {};
    export type ResponseBody = CheckHealthData;
  }

  /**
   * No description
   * @tags dbtn/module:bot
   * @name telegram_webhook
   * @summary Telegram Webhook
   * @request POST:/routes/bot/telegram/webhook
   */
  export namespace telegram_webhook {
    export type RequestParams = {};
    export type RequestQuery = {
      /** Secret */
      secret?: string | null;
    };
    export type RequestBody = TgUpdate;
    export type RequestHeaders = {
      /** X-Tg-Secret */
      "X-TG-SECRET"?: string | null;
    };
    export type ResponseBody = TelegramWebhookData;
  }

  /**
   * No description
   * @tags dbtn/module:bot
   * @name telegram_test
   * @summary Telegram Test
   * @request POST:/routes/bot/telegram/test
   */
  export namespace telegram_test {
    export type RequestParams = {};
    export type RequestQuery = {
      /** Chat Id */
      chat_id: string;
      /** Text */
      text: string;
    };
    export type RequestBody = never;
    export type RequestHeaders = {};
    export type ResponseBody = TelegramTestData;
  }
}
