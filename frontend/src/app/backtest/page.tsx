import { redirect } from "next/navigation";

export default function LegacyBacktestRedirect() {
  redirect("/memories?tab=insights");
}
