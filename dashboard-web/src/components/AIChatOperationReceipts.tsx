import { Button } from "@/components/ui/Button";
import type { CampusOperationReceipt } from "@/lib/types";

const labels = {
  survey_read: "问卷状态已核验",
  survey_save: "问卷已保存",
  survey_publish: "问卷已发布",
  library_query: "预约查询已核验",
  library_reserve: "预约结果已核验",
  library_cancel: "预约已取消",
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
    <details className="ai-turn-trace">
      <summary
        className="ai-turn-trace-toggle"
        aria-label="应用执行详情"
        style={{ display: "list-item", cursor: "pointer" }}
      >
        执行详情 · {receipts.length} 项应用回执
      </summary>
      <section aria-label="应用执行回执" className="ai-turn-trace-detail">
        {receipts.map((receipt) =>
          "result_source" in receipt ? (
            <article key={receipt.id}>
              <p>
                <strong>
                  应用执行回执 ·{" "}
                  {receipt.action === "library_cancel" && receipt.ended
                    ? "预约已提前结束"
                    : labels[receipt.action]}
                </strong>
              </p>
              <p>
                {[
                  receipt.seat,
                  receipt.date,
                  receipt.start_time && receipt.end_time
                    ? `${receipt.start_time}–${receipt.end_time}`
                    : "",
                ]
                  .filter(Boolean)
                  .join(" · ") || receipt.title}
              </p>
              <p>
                {receipt.action === "library_query"
                  ? receipt.absence_verified
                    ? "当前查询范围中没有该预约"
                    : `已核实 ${receipt.count ?? 0} 条预约`
                  : receipt.action === "library_cancel"
                    ? receipt.ended
                      ? "已从官方接口回读确认提前结束"
                      : "已从官方接口回读确认取消"
                    : receipt.business_status === "awaiting_review" ||
                        receipt.status === "awaiting_review"
                      ? "已提交，等待审核"
                      : receipt.business_status === "scheduled"
                        ? "预约已创建，待生效"
                        : receipt.business_status === "approved"
                          ? "预约已审核通过"
                          : receipt.business_status === "active"
                            ? "预约生效中"
                            : "已从官方接口回读确认预约"}
              </p>
              <p>
                {receipt.booking_id ? `预约编号 ${receipt.booking_id} · ` : ""}
                {receipt.created_at
                  ? new Date(receipt.created_at).toLocaleString("zh-CN")
                  : "已保存记录"}
              </p>
            </article>
          ) : (
            <article key={receipt.id}>
              <p>
                <strong>应用执行回执 · {labels[receipt.action]}</strong>
              </p>
              <p>
                {receipt.title}：{receipt.published ? "已发布" : "草稿"}，
                {receipt.question_count}题、{receipt.answer_field_count}
                个回答字段，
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
          ),
        )}
      </section>
    </details>
  );
}
