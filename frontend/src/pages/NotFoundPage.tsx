/** 404 fallback. */

import { Link } from "react-router-dom";

import { EmptyState } from "../components/States";
import { IconSearch } from "../components/icons";

export function NotFoundPage() {
  return (
    <div className="page">
      <EmptyState
        icon={<IconSearch size={20} />}
        title="Page not found"
        hint="The route you requested does not exist in this workspace."
        action={
          <Link to="/" className="btn btn-sm mt-2">
            Back to overview
          </Link>
        }
      />
    </div>
  );
}
