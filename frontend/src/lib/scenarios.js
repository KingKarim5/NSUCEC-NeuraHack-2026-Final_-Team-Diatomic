// Plain-language description of the brief's replay scenarios (A-E) and the B+C combination.
// Deliberately dataset-neutral: which areas a scenario touches and how much data it carries come
// from the scenario files at runtime (GET /api/scenarios), never from this file.
import { Layers, MessagesSquare, Receipt, ThermometerSun, WifiOff, Wrench } from "lucide-react";

export const SCENARIO_META = {
  A: {
    title: "Billing-cycle spike",
    tag: "Data artefact",
    icon: Receipt,
    accent: "#d28e05",
    arrives: "A billing batch posts a sudden jump in billed water use for an area. The water actually sent into the area does not change.",
    expect: [
      "Recognised as a billing / meter-reading error, not a leak",
      "Marked “Data check” and moved down the queue",
      "Next step: review the billing batch - no crew is sent",
    ],
  },
  B: {
    title: "Citizen report flood",
    tag: "Social media",
    icon: MessagesSquare,
    accent: "#e24d8b",
    arrives: "A burst of “no water” complaints arrives for an area - most are reposts of one social thread - while its meters and pressure stay normal.",
    expect: [
      "Reposts are merged, so a viral post counts once, not many times",
      "Marked “Verify first” and flagged for a human check",
      "Does not jump above the real leaks; next step is to call reporters back and take a pressure reading",
    ],
  },
  C: {
    title: "Pressure sensors go stale",
    tag: "Data feed",
    icon: WifiOff,
    accent: "#9887ef",
    arrives: "Pressure feeds freeze or go offline in some areas, while others keep reporting live.",
    expect: [
      "Only the affected areas are marked “Sensor data delayed”",
      "Last known readings are used and confidence is lowered - never shown as certain",
      "Next step: check on site instead of trusting the rank alone",
    ],
  },
  D: {
    title: "Heatwave plus a real leak",
    tag: "Two causes",
    icon: ThermometerSun,
    accent: "#e76624",
    arrives: "Hot weather pushes water use up in an area while its overnight flow also keeps climbing. The data clock moves two days ahead.",
    expect: [
      "Both causes are named - the heat does not hide the leak",
      "Shows how much of the rise the heat explains, and how much it does not",
      "Areas without fresh readings get a “late data” notice and lower confidence",
    ],
  },
  E: {
    title: "Leak repaired, case closes",
    tag: "Closing the loop",
    icon: Wrench,
    accent: "#0aac23",
    arrives: "The field system reports the area's leak work order as repaired, and the area's readings return to normal.",
    expect: [
      "The linked case closes automatically, keeping its owner on record",
      "The area drops down the queue",
      "It is not reopened by leftover weak signals",
    ],
  },
  BC: {
    title: "Report flood + stale sensors",
    tag: "Combined",
    icon: Layers,
    accent: "#338ced",
    arrives: "Scenarios B and C arrive together on the same baseline.",
    expect: [
      "The flooded area stays “Verify first”",
      "Areas with frozen sensors are “Sensor data delayed”",
      "Each behaviour holds on its own - there is no global switch",
    ],
  },
};

export const scenarioMeta = (id, apiTitle) =>
  SCENARIO_META[id] || { title: apiTitle || `Scenario ${id}`, tag: "Replay", icon: Layers, accent: "#338ced", arrives: "New data from this scenario's files.", expect: [] };

const ENTITY = {
  citizen_reports: ["citizen report", "citizen reports"],
  dma_metrics: ["meter reading", "meter readings"],
  pressure_feed_status: ["pressure sensor update", "pressure sensor updates"],
  work_order_update: ["work-order update", "work-order updates"],
  pressure_events: ["pressure event", "pressure events"],
  work_orders: ["work order", "work orders"],
};
export const dataLabel = (entity, n) => {
  const [one, many] = ENTITY[entity] || [entity.replaceAll("_", " "), entity.replaceAll("_", " ")];
  return `${n} ${n === 1 ? one : many}`;
};
