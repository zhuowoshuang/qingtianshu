import PageShell from "@/components/layout/PageShell";

export default function ReportsLoading() {
  return (
    <PageShell title="研究与记忆报告" subtitle="加载中..." hideSearch mobileTitleOffset>
      <div className="grid min-h-[400px] place-items-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary-600 border-t-transparent" />
      </div>
    </PageShell>
  );
}
