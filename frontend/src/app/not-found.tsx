import { ErrorState } from "@/components/states";
import { t } from "@/i18n";

export default function NotFound() {
  return (
    <div className="pt-10">
      <ErrorState title={t.error.pageNotFoundTitle} body={t.error.pageNotFoundBody} backHref="/" />
    </div>
  );
}
