import PageShell from "@/components/layout/PageShell";
import { SkeletonTable } from "@/components/ui/Skeleton";

export default function StocksLoading() {
  return (
    <PageShell title="公司研究库" subtitle="正在加载评分数据..." hideSearch mobileTitleOffset>
      <SkeletonTable />
    </PageShell>
  );
}
