import { redirect } from "next/navigation";

export default async function LegacyReportDetailRedirect({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  redirect(`/reports?view=research&report_id=${encodeURIComponent(id)}`);
}
