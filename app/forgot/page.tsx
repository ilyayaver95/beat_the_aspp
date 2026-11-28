import { redirect } from "next/navigation";

import { auth } from "@/auth";
import { AuthLayout } from "@/components/AuthLayout";

import { ForgotForm } from "./ForgotForm";

export default async function ForgotPage() {
  // Already signed in? There is nothing to recover.
  const session = await auth();
  if (session?.user) redirect("/portfolio");

  return (
    <AuthLayout
      title="Reset your password"
      subtitle="We'll email you a 6-digit code."
    >
      <ForgotForm />
    </AuthLayout>
  );
}
