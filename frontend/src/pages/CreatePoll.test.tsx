import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PlanDraft } from "../api/ai";
import { PageTitleContext } from "../context/usePageTitle";
import { toDatetimeLocalValue } from "../utils/date";
import CreatePoll from "./CreatePoll";

vi.mock("../context/useAuth", () => ({ useAuth: () => ({ user: { id: 1 } }) }));
vi.mock("../components/LocationSearch", () => ({ default: () => null }));
vi.mock("../components/EventLocation", () => ({ default: () => null }));

const draft: PlanDraft = {
  kind: "poll",
  title: "Cena de fin de año",
  description: "A definir el lugar",
  location: null,
  duration_minutes: 180,
  max_attendees: null,
  dates: ["2031-12-12T21:00:00-03:00", "2031-12-13T21:00:00-03:00", "2031-12-19T21:00:00-03:00"],
  warnings: [],
};

function renderCreatePoll(state?: unknown) {
  return render(
    <PageTitleContext.Provider value={{ title: "", setTitle: () => {} }}>
      <MemoryRouter initialEntries={[{ pathname: "/polls/new", state }]}>
        <Routes>
          <Route path="/polls/new" element={<CreatePoll />} />
        </Routes>
      </MemoryRouter>
    </PageTitleContext.Provider>,
  );
}

afterEach(() => {
  vi.useRealTimers();
});

function dateInputs(container: HTMLElement) {
  return [...container.querySelectorAll<HTMLInputElement>('input[type="datetime-local"]')].map((i) => i.value);
}

describe("CreatePoll with a draft from 'Create with AI'", () => {
  it("starts with the draft's values and one row per date", () => {
    const { container } = renderCreatePoll({ aiDraft: draft });

    expect(screen.getByDisplayValue(draft.title)).toBeTruthy();
    expect(screen.getByDisplayValue(draft.description!)).toBeTruthy();
    expect(screen.getByDisplayValue("3")).toBeTruthy();
    expect(dateInputs(container)).toEqual(draft.dates.map((d) => toDatetimeLocalValue(new Date(d))));
  });

  it("keeps two rows on screen when the draft found fewer dates", () => {
    const one = renderCreatePoll({ aiDraft: { ...draft, dates: [draft.dates[0]] } });
    expect(dateInputs(one.container)).toEqual([toDatetimeLocalValue(new Date(draft.dates[0])), ""]);
    one.unmount();

    const none = renderCreatePoll({ aiDraft: { ...draft, dates: [] } });
    expect(dateInputs(none.container)).toEqual(["", ""]);
  });
});

describe("CreatePoll without a draft", () => {
  it("starts empty, with two empty date rows and the default duration", () => {
    const { container } = renderCreatePoll();

    expect(dateInputs(container)).toEqual(["", ""]);
    expect(screen.getByDisplayValue("3")).toBeTruthy();
  });

  it("does not let any date be earlier than now, and follows the clock", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2031, 0, 2, 10, 30, 15));
    const { container } = renderCreatePoll();
    const mins = () =>
      [...container.querySelectorAll<HTMLInputElement>('input[type="datetime-local"]')].map((i) => i.min);

    expect(mins()).toEqual(["2031-01-02T10:30", "2031-01-02T10:30"]);

    // A form left open for a while must not offer a time that has already gone by.
    act(() => {
      vi.advanceTimersByTime(5 * 60_000);
    });
    expect(mins()).toEqual(["2031-01-02T10:35", "2031-01-02T10:35"]);
  });
});
