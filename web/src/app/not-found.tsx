import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-[44rem] px-4 py-20 sm:px-6">
      <title>Page not found · Healthcare Intelligence</title>
      <h1 className="text-title leading-none">There’s nothing at this address</h1>
      <p className="mt-4 text-lede">The link may be out of date or mistyped.</p>
      <p className="mt-6 flex flex-wrap gap-x-6 font-bold">
        <Link href="/" className="underline underline-offset-4 hover:text-accent">
          Compare two counties
        </Link>
        <Link href="/workspace?state=GA" className="underline underline-offset-4 hover:text-accent">
          Open the overview
        </Link>
      </p>
    </main>
  );
}
