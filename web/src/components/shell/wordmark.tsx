/** The name, set like the top line of a label. */
export function Wordmark({ compact = false }: { compact?: boolean }) {
  return compact ? (
    <span className="text-lg leading-none font-black tracking-[-0.04em]">
      <span aria-hidden>HI</span>
      <span className="sr-only">Healthcare Intelligence</span>
    </span>
  ) : (
    <span className="block text-[21px] leading-[0.95] font-black tracking-[-0.04em]">Healthcare Intelligence</span>
  );
}
