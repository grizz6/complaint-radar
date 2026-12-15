/** Tableau's own tool for showing a dashboard inside another page. */
export const TABLEAU = "https://public.tableau.com";
export const WORKBOOK = `${TABLEAU}/views/ComplaintRadar_17972048001850`;

interface Worksheet {
  getSelectedMarksAsync(): Promise<{ data: { totalRowCount: number }[] }>;
  clearSelectedMarksAsync(): Promise<void>;
}

interface Parameter {
  name: string;
  currentValue: { value: unknown };
  allowableValues: { allowableValues?: { value: unknown }[] };
}

/** The parts of Tableau's tool this site uses. */
export interface Viz extends HTMLElement {
  src: string;
  width: string;
  height: string;
  toolbar: string;
  hideTabs: boolean;
  workbook: {
    activeSheet: { name: string; worksheets?: Worksheet[] };
    activateSheetAsync(name: string): Promise<unknown>;
    getParametersAsync(): Promise<Parameter[]>;
    changeParameterValueAsync(name: string, value: string): Promise<unknown>;
  };
}

type ParameterChanged = CustomEvent<{
  getParameterAsync(): Promise<Pick<Parameter, "name" | "currentValue">>;
}>;
type TabSwitched = CustomEvent<{ newSheetName: string }>;

/** Loaded only when someone opens the Dashboard page. */
export const loadTableau = (): Promise<unknown> =>
  import(/* @vite-ignore */ `${TABLEAU}/javascripts/api/tableau.embedding.3.latest.min.js`);

/** Puts one page of the dashboard into an element. Says what happens in it. */
export function openViz(
  place: HTMLElement,
  view: string,
  on: {
    ready: () => void;
    failed: () => void;
    bank: (name: string) => void;
    page: (name: string) => void;
  },
): Viz {
  const viz = document.createElement("tableau-viz") as Viz;
  viz.src = `${WORKBOOK}/${view}`;
  viz.toolbar = "hidden";
  viz.hideTabs = true;
  viz.width = "1200px";
  viz.addEventListener("firstinteractive", on.ready);
  viz.addEventListener("vizloaderror", on.failed);
  viz.addEventListener("tabswitched", (event) => on.page((event as TabSwitched).detail.newSheetName));
  viz.addEventListener("parameterchanged", async (event) => {
    const { name, currentValue } = await (event as ParameterChanged).detail.getParameterAsync();
    if (name === "Company") on.bank(String(currentValue.value));
  });
  // Tableau fades everything except a clicked mark, and lets people select a guide line. The gold
  // color already shows the choice, so the selection itself goes away once the charts have moved.
  let clearing: ReturnType<typeof setTimeout> | undefined;
  viz.addEventListener("markselectionchanged", () => {
    clearTimeout(clearing);
    clearing = setTimeout(async () => {
      for (const sheet of viz.workbook?.activeSheet.worksheets ?? []) {
        const { data } = await sheet.getSelectedMarksAsync();
        if (data.some((table) => table.totalRowCount > 0)) await sheet.clearSelectedMarksAsync();
      }
    }, 500);
  });
  place.append(viz);
  return viz;
}

/**
 * Makes a choice in the dashboard, if it has that choice. The published version can be older than
 * the site. Never put a choice in the dashboard's address instead: its tables have columns with
 * the same names, so Tableau would also hide every other bank.
 */
export async function choose(viz: Viz, choices: Record<string, string>): Promise<void> {
  for (const parameter of await viz.workbook.getParametersAsync()) {
    const wanted = choices[parameter.name];
    const known = parameter.allowableValues.allowableValues?.some((v) => v.value === wanted);
    if (wanted !== undefined && known && parameter.currentValue.value !== wanted)
      await viz.workbook.changeParameterValueAsync(parameter.name, wanted);
  }
}
