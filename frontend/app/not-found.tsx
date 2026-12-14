import { EmptyState } from "@/components/ui";

export default function NotFound() {
  return (
    <EmptyState
      title="This page is outside the workspace"
      detail="Return to your overview to continue."
      href="/"
      action="Back to overview"
    />
  );
}
