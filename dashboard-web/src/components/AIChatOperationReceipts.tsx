import { Button } from "@/components/ui/Button";
import type { CampusOperationReceipt } from "@/lib/types";

const labels = {
  survey_read: "问卷状态已核验",
  survey_save: "问卷已保存",
  survey_publish: "问卷已发布",
};

export function AIChatOperationReceipts({
  receipts = [],
  onOpen,
}: {
  receipts?: CampusOperationReceipt[];
  onOpen: (url: string) => void;
}) {
  if (!receipts.length) return null;
  return (
    <section aria-label="应用执行回执" className="ai-result-notice">
      {receipts.map((receipt) => (
        <article key={receipt.id}>
          <p>
            <strong>应用执行回执 · {labels[receipt.action]}</strong>
          </p>
          <p>
            {receipt.title}：{receipt.published ? "已发布" : "草稿"}，
            {receipt.question_count}题、{receipt.answer_field_count}个回答字段，
            {receipt.answer_count}答卷。
          </p>
          <p>
            问卷编号 {receipt.questionnaire_id} ·{" "}
            {receipt.created_at
              ? new Date(receipt.created_at).toLocaleString("zh-CN")
              : "已保存记录"}
          </p>
          <Button
            type="button"
            variant="link"
            size="sm"
            onClick={() => onOpen(receipt.fill_url)}
          >
            打开填写链接
          </Button>
        </article>
      ))}
    </section>
  );
}
