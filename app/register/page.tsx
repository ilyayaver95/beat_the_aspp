import { redirect } from "next/navigation";

import { auth } from "@/auth";
import { AuthLayout } from "@/components/AuthLayout";

import { RegisterForm } from "./RegisterForm";

export default async function RegisterPage() {
  const session = await auth();
  if (session?.user) redirect("/portfolio");

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Your portfolio is private to your account."
    >
      <RegisterForm />
    </AuthLayout>
  );
}
