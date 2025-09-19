/** HTTPValidationError */
export interface HTTPValidationError {
  /** Detail */
  detail?: ValidationError[];
}

/** HealthResponse */
export interface HealthResponse {
  /** Status */
  status: string;
}

/** TgChat */
export interface TgChat {
  /** Id */
  id: number;
}

/** TgFrom */
export interface TgFrom {
  /** Id */
  id: number;
  /** Is Bot */
  is_bot?: boolean | null;
  /** First Name */
  first_name?: string | null;
  /** Username */
  username?: string | null;
}

/** TgMessage */
export interface TgMessage {
  /** Message Id */
  message_id: number;
  /** Date */
  date: number;
  chat: TgChat;
  /** Text */
  text?: string | null;
  from?: TgFrom | null;
}

/** TgUpdate */
export interface TgUpdate {
  /** Update Id */
  update_id: number;
  message?: TgMessage | null;
}

/** ValidationError */
export interface ValidationError {
  /** Location */
  loc: (string | number)[];
  /** Message */
  msg: string;
  /** Error Type */
  type: string;
}

/** WebhookReply */
export interface WebhookReply {
  /** Ok */
  ok: boolean;
  /** Chat Id */
  chat_id?: string | null;
  /** Text */
  text?: string | null;
  /**
   * Logged At
   * @format date-time
   */
  logged_at: string;
}

export type CheckHealthData = HealthResponse;

export interface TelegramWebhookParams {
  /** Secret */
  secret?: string | null;
}

export type TelegramWebhookData = WebhookReply;

export type TelegramWebhookError = HTTPValidationError;

export interface TelegramTestParams {
  /** Chat Id */
  chat_id: string;
  /** Text */
  text: string;
}

export type TelegramTestData = WebhookReply;

export type TelegramTestError = HTTPValidationError;
