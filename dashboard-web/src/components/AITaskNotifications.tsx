import {
  type AITaskNotificationOptions,
  useAITaskNotifications,
} from "@/lib/useAITaskNotifications";

export type { AITaskNotice } from "@/lib/useAITaskNotifications";
export type AITaskNotificationsProps = AITaskNotificationOptions;

export function AITaskNotifications(props: AITaskNotificationsProps) {
  useAITaskNotifications(props);
  return null;
}
