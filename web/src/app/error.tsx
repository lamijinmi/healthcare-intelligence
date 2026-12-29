"use client";

import { Button } from "@/components/ui/button";

export default function PageError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main role="alert" className="mx-auto max-w-[44rem] px-4 py-20 sm:px-6">
      <h1 className="text-title leading-none">This page stopped working</h1>
      <p className="mt-4 mb-6 text-lede">Your data is fine. Try the page again, and if it keeps failing, reload the browser tab.</p>
      <Button variant="primary" onClick={reset}>
        Try again
      </Button>
    </main>
  );
}
