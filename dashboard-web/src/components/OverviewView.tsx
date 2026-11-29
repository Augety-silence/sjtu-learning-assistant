import type { AssignmentTarget } from "@/components/AssignmentsView";
import type { ViewName } from "@/lib/types";
import { V2Overview } from "@/v2/Overview";
export function OverviewView(props: {
  navigate: (view: ViewName) => void;
  onAssignment?: (target: AssignmentTarget) => void;
  onAskAI?: (prompt: string) => void;
}) {
  return <V2Overview {...props} />;
}
