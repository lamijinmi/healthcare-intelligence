"use client";

import { Command } from "cmdk";
import { useState } from "react";

import { geoName } from "@/lib/geo";
import type { CountyValue } from "@/lib/types";

export interface Place extends CountyValue {
  place: string;
}

const MAX_SHOWN = 50;

const words = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .replace(/\bsaint\b/g, "st")
    .trim();

/** Counties whose name, state or "county" starts with each typed word: best match first, then the state already on screen. */
function findCounties(places: Place[], typed: string, state: string): Place[] {
  const query = words(typed);
  if (!query) return [];
  return places
    .map((p) => ({ p, text: words(`${p.place.replace(/, \w+$/, "")} county parish borough ${p.state_abbr} ${geoName(p.state_abbr)}`) }))
    .filter(({ text }) => query.split(" ").every((q) => ` ${text}`.includes(` ${q}`)))
    .sort((a, b) => Number(b.text.startsWith(query)) - Number(a.text.startsWith(query)) || Number(b.p.state_abbr === state) - Number(a.p.state_abbr === state) || a.p.place.localeCompare(b.p.place))
    .slice(0, MAX_SHOWN)
    .map(({ p }) => p);
}

export function CountyPicker({ label, places, value, onPick }: { label: string; places: Place[]; value: Place; onPick: (fips: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const matches = findCounties(places, draft ?? "", value.state_abbr);
  const open = Boolean(draft?.trim());
  const pick = (p: Place) => {
    onPick(p.county_fips);
    setDraft(null);
  };

  return (
    <Command label={label} shouldFilter={false} className="relative">
      <label className="block">
        <span className="font-black">{label}</span>
        <Command.Input asChild value={draft ?? value.place} onValueChange={setDraft}>
          {/* eslint-disable-next-line jsx-a11y/role-supports-aria-props -- cmdk adds role="combobox" but always reports the list as open */}
          <input
            aria-expanded={open}
            onFocus={(e) => e.target.select()}
            onClick={(e) => draft === null && e.currentTarget.select()}
            onKeyDown={(e) => e.key === "Escape" && setDraft(null)}
            onBlur={() => (matches.length === 1 ? pick(matches[0]!) : setDraft(null))}
            className="mt-1 block h-12 w-full border-2 border-ink bg-page px-3 text-lg"
          />
        </Command.Input>
      </label>
      {open ? (
        // Pressing the mouse here must not blur the box, or the list closes before the click lands.
        <Command.List onMouseDown={(e) => e.preventDefault()} className="absolute inset-x-0 top-full z-10 max-h-72 overflow-y-auto border-2 border-t-0 border-ink bg-page">
          <Command.Empty className="px-3 py-2.5">No county here matches “{draft?.trim()}”.</Command.Empty>
          {matches.map((p) => (
            <Command.Item key={p.county_fips} value={p.county_fips} onSelect={() => pick(p)} className="cursor-default px-3 py-2 text-lg aria-selected:bg-ink aria-selected:text-page">
              {p.place}
            </Command.Item>
          ))}
        </Command.List>
      ) : null}
    </Command>
  );
}
