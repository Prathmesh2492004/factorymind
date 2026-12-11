import { Suspense } from "react";
import { IncidentsView } from "./IncidentsView";

// IncidentsView reads ?id= from the URL, so it renders inside a Suspense boundary.
export default function IncidentsPage() {
  return (
    <Suspense fallback={null}>
      <IncidentsView />
    </Suspense>
  );
}
