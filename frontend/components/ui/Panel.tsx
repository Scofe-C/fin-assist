/**
 * A titled region separated by a hairline. Not a card: no shadow, no radius, no
 * background of its own except the panel surface, because a page of floating
 * rounded boxes is the first thing that reads as a template rather than an
 * instrument.
 *
 * `meta` is the right-hand end of the title rule -- a count, an `as_of`, a state.
 * It is a slot rather than a prop type because what belongs there differs per
 * panel, and every one of them needs something.
 */
export function Panel({
  title,
  meta,
  children,
}: {
  title: string;
  meta?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="border-border bg-surface border">
      <div className="border-border flex items-baseline justify-between border-b px-3 py-1.5">
        <h2 className="label">{title}</h2>
        {meta ? <div className="label">{meta}</div> : null}
      </div>
      <div className="px-3 py-2">{children}</div>
    </section>
  );
}
