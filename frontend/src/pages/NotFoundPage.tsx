import { Link } from "react-router-dom";
import { EmptyState } from "@/components/ui";
import { homePath, useAuth } from "@/lib/auth";
import { SearchX } from "lucide-react";

export default function NotFoundPage() {
  const { user } = useAuth();
  return (
    <EmptyState icon={SearchX} title="Page not found" action={<Link className="text-sm font-medium text-brand-800 hover:underline" to={homePath(user)}>Go to my dashboard</Link>}>
      The page you requested does not exist or you do not have access to it.
    </EmptyState>
  );
}
