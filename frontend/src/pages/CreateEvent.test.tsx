import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PlanDraft } from "../api/ai";
import { PageTitleContext } from "../context/usePageTitle";
import i18n from "../i18n";
import { toDatetimeLocalValue } from "../utils/date";
import CreateEvent from "./CreateEvent";

// Google Maps cannot load here and the form does not need it for what these tests check.
vi.mock("../components/LocationSearch", () => ({ default: () => null }));
vi.mock("../components/EventLocation", () => ({ default: () => null }));

const draft: PlanDraft = {
  kind: "event",
  title: "Asado en lo de Mario",
  description: "Cada uno lleva su bebida",
  location: "Parque Centenario",
  duration_minutes: 270,
  max_attendees: 8,
  dates: ["2031-05-10T21:00:00-03:00"],
  warnings: [],
};

function renderCreateEvent(state?: unknown) {
  return render(
    <PageTitleContext.Provider value={{ title: "", setTitle: () => {} }}>
      <MemoryRouter initialEntries={[{ pathname: "/events/new", state }]}>
        <Routes>
          <Route path="/events/new" element={<CreateEvent />} />
        </Routes>
      </MemoryRouter>
    </PageTitleContext.Provider>,
  );
}

function startsAtInput(container: HTMLElement) {
  return container.querySelector<HTMLInputElement>('input[type="datetime-local"]')!;
}

afterEach(() => {
  vi.useRealTimers();
});

describe("CreateEvent with a draft from 'Create with AI'", () => {
  it("starts with the draft's values in the form", () => {
    const { container } = renderCreateEvent({ aiDraft: draft });

    expect(screen.getByDisplayValue(draft.title)).toBeTruthy();
    expect(screen.getByDisplayValue(draft.description!)).toBeTruthy();
    // 270 minutes is 4.5 hours.
    expect(screen.getByDisplayValue("4.5")).toBeTruthy();
    expect(startsAtInput(container).value).toBe(toDatetimeLocalValue(new Date(draft.dates[0])));
    // The draft set a limit of 8, so the switch is on and the limit shown.
    expect(screen.getByDisplayValue("8")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain(i18n.t("aiPlan.reviewNotice"));
  });

  it("leaves the date empty when the draft found none, and the limit off when it has none", () => {
    const { container } = renderCreateEvent({
      aiDraft: { ...draft, dates: [], max_attendees: null },
    });

    expect(startsAtInput(container).value).toBe("");
    expect(screen.queryByDisplayValue("8")).toBeNull();
    expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  });

  it("does not overwrite what the user typed when the page renders again", () => {
    const { rerender } = renderCreateEvent({ aiDraft: draft });

    fireEvent.change(screen.getByDisplayValue(draft.title), { target: { value: "Cumple de Ana" } });
    rerender(
      <PageTitleContext.Provider value={{ title: "other", setTitle: () => {} }}>
        <MemoryRouter initialEntries={[{ pathname: "/events/new", state: { aiDraft: draft } }]}>
          <Routes>
            <Route path="/events/new" element={<CreateEvent />} />
          </Routes>
        </MemoryRouter>
      </PageTitleContext.Provider>,
    );

    expect(screen.getByDisplayValue("Cumple de Ana")).toBeTruthy();
    expect(screen.queryByDisplayValue(draft.title)).toBeNull();
  });
});

describe("CreateEvent without a draft", () => {
  it("starts empty, with the default duration and no limit", () => {
    const { container } = renderCreateEvent();

    expect(startsAtInput(container).value).toBe("");
    expect(screen.getByDisplayValue("3")).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("does not let the start be earlier than now, and follows the clock", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2031, 0, 2, 10, 30, 15));
    const { container } = renderCreateEvent();

    expect(startsAtInput(container).min).toBe("2031-01-02T10:30");

    // A form left open for a while must not offer a time that has already gone by.
    act(() => {
      vi.advanceTimersByTime(5 * 60_000);
    });
    expect(startsAtInput(container).min).toBe("2031-01-02T10:35");
  });
});
