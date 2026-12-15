import dashboard from "./dashboard.json";
import {
  change,
  companyNames,
  MEASURES,
  month,
  ordinal,
  place,
  ranked,
  rate,
  share,
  whole,
  type Companies,
  type MeasureId,
  type Summary,
} from "./data";
import { companyLink, compareLink, dashboardLink } from "./routes";

export interface Answer {
  text: string;
  /** Numbers behind the answer, drawn as small bars. */
  rows?: { name: string; value: number; label: string }[];
  links?: { label: string; href: string }[];
  next?: string[];
  /** The text reads like a complaint, so the visitor can send it to the classifier. */
  complaint?: boolean;
  /** What was asked, without names, so "and Chase?" can repeat it. */
  topic?: string;
}

export interface Facts {
  summary: Summary;
  companies: Companies;
  /** Companies on the page, or in the question before, so "it" has a meaning. */
  about?: string[];
  /** The topic of the question before. */
  before?: string;
}

const ALL: MeasureId = "all_per_billion_deposits";
const CHECKING: MeasureId = "checking_per_billion_deposits";
const MORTGAGE: MeasureId = "mortgage_per_1000_loans";

/** What people call these companies, besides the full name. */
const NICKNAMES: Record<string, string[]> = {
  "JPMorgan Chase": ["chase", "jp morgan", "jpmorgan", "jpm"],
  "Bank of America": ["bofa", "boa", "b of a"],
  Citibank: ["citi", "citigroup"],
  "American Express": ["amex"],
  "Capital One": ["cap one", "capitalone", "discover"],
  "Goldman Sachs": ["goldman", "marcus", "apple card"],
  "Wells Fargo": ["wells"],
  "Rocket Mortgage (with Mr. Cooper)": ["rocket", "rocket mortgage", "mr cooper", "mr. cooper"],
  "U.S. Bank": ["us bank", "u.s. bank", "usbank"],
  "M&T Bank": ["m&t", "mt bank", "m and t"],
  "TD Bank US": ["td", "td bank"],
  "BMO US": ["bmo"],
  "Barclays US": ["barclays"],
  "Santander US": ["santander"],
  "Navy Federal": ["nfcu"],
  "Bread Financial": ["bread", "comenity"],
  Ally: ["ally bank"],
  "Freedom Mortgage": ["freedom"],
  Huntington: ["huntington bank"],
  Citizens: ["citizens bank"],
};

/** Names people know that are counted inside another company here. */
const COUNTED_WITH: [RegExp, string][] = [
  [/\bdiscover\b/, "Discover is counted with Capital One, because they merged."],
  [/\bmr\.? cooper\b/, "Mr. Cooper is counted with Rocket Mortgage, because they merged."],
  [/\bapple card\b/, "Goldman Sachs is the bank behind the Apple Card."],
];

/** Words for a product, then its name in the company files and in the national figures. */
const PRODUCTS: [RegExp, string, string][] = [
  [/\bcredit report|\bcredit scores?\b|credit bureau/, "Credit reporting", ""],
  [/\bcredit cards?\b|\bcards?\b/, "Credit card", "Credit card"],
  [/\bmortgages?\b|\bhome loans?\b|\bescrow\b/, "Mortgage", "Mortgage"],
  [/\bchecking\b|\bsavings?\b|bank accounts?|everyday bank/, "Checking or savings account", "Checking, savings"],
  [/\bdebt collect|\bcollections?\b|\bcollectors?\b/, "Debt collection", "Debt collection"],
  [/\bstudent loans?\b/, "Student loan", "Student loan"],
  [/\b(car|auto|vehicle) (loans?|leases?)\b/, "Vehicle loan or lease", "Vehicle loan"],
  [/\bzelle\b|money transfers?|\bcrypto/, "Money transfer or virtual currency", "Money transfer, crypto"],
  [/\bprepaid\b/, "Prepaid card", "Prepaid card"],
  [/\bpayday\b|personal loans?/, "Payday, title or personal loan", "Payday, personal loan"],
];

const TOPIC = {
  fixes: /refund|money back|reimburs|relief|remed|\bfix|compensat|make it right|makes it right|get (something|anything|money)/,
  replies: /on time|\breply|\brepl(y|ies)\b|respond|response|answers?\b|\blate\b|quick|\bslow/,
  jumps: /jump|spike|unusual|surge|worst month|busiest/,
  trend: /worse\b|rising|\brise|\brose|grow|grew|increas|going up|trend|chang|over time|better\b|improv|fall|fell|drop|decreas|going down|year/,
  about: /complain(ing|ts?)? (about|of)\b|what (do|are) (people|customers)|which products?|what products?|biggest (issue|problem)|main (issue|problem)|\bwhy\b/,
  count: /how many|\bcount\b|number of|\btotal\b/,
};

export function answer(question: string, facts: Facts): Answer {
  const { rest, reply } = respond(question, facts);
  return { ...reply, topic: rest };
}

/** Well-known names people may try that are not in this data. */
const NOT_COVERED =
  /\b(chime|hsbc|regions( bank)?|key ?bank|charles schwab|schwab|varo|cash app|paypal|venmo|equifax|experian|transunion|affirm|klarna|afterpay|robinhood|coinbase|credit karma|lending ?club|upstart|onemain|navient|mohela|credit one|first citizens|comerica|zions|etrade|e-trade|fidelity|vanguard|loan ?depot|united wholesale|uwm)\b/;

function respond(question: string, facts: Facts): { rest: string; reply: Answer } {
  const asked = ` ${question.toLowerCase().replaceAll("’", "'").replace(/'s\b/g, "").replace(/\s+/g, " ").trim()} `;
  const { summary, companies, about = [], before = "" } = facts;
  const names = companyNames(summary);
  const named = findCompanies(asked, names);
  let found = named.found;
  // What is left once the names are out, so "Freedom Mortgage" is not read as a product.
  let rest = named.rest;
  const say = (reply: Answer) => ({ rest, reply });

  if (readsLikeComplaint(question))
    return say({
      text: "That reads like a complaint. I can find which product it is about, the way a bank could send it to the right team.",
      complaint: true,
      next: found.slice(0, 1).map((name) => `How is ${name} doing?`),
    });

  const stranger = asked.match(NOT_COVERED)?.[0];
  if (stranger && found.length === 0)
    return say({
      text: `${stranger.replace(/\b[a-z]/g, (letter) => letter.toUpperCase())} is not one of the ${names.length} companies here. The site covers large banks and lenders that could be matched to federal size records.`,
      next: ["Which companies are covered?", "Who is highest for its size?"],
    });

  const talk = smallTalk(asked);
  if (talk) return say(talk);
  const meta = explain(asked, summary, names, found);
  if (meta) return say(meta);

  const states = findStates(question);
  const state = states[0];
  const when = findTime(asked);
  // "How about refunds?" or "is it getting worse?" is about whatever came before.
  const pointsBack = /\b(it|its|they|their|them|this|these|that|both)\b|^ (and|what about|how about) /;
  const everybody =
    /^ (who|which (bank|compan|lender|state)|what (bank|compan|lender|state))/.test(asked) ||
    /\b(all|every|each) (bank|compan|lender|of them)/.test(asked);
  if (found.length === 0 && !state && about.length > 0 && !everybody && pointsBack.test(asked))
    found = about;
  // "And Chase?" asks the question before again, about someone else.
  if (/^ (and|what about|how about|same for|or) /.test(asked) && !when && !hasTopic(rest))
    rest = `${rest}${before} `;

  if (found.length > 1) return say(compare(rest, found.slice(0, 3), facts));
  if (found.length === 1) {
    const reply = when
      ? companyThen(found[0]!, when, companies)
      : oneCompany(rest, found[0]!, facts);
    const notes = COUNTED_WITH.filter(([word]) => word.test(asked)).map(([, note]) => note);
    if (/\bsafe\b|should i|\btrust\b/.test(asked))
      notes.push("Complaints can't tell you whether a company is safe or right for you.");
    if (state) notes.push(`This data does not split one company by state, so this is not only ${state.name}.`);
    return say({ ...reply, text: [...notes, reply.text].join(" ") });
  }
  if (state) return say(states.length > 1 ? someStates(states) : oneState(state));
  if (when) return say(everyoneThen(when, companies));
  if (/\bstates?\b|\bwhere\b|\bregion|\bcountry\b/.test(asked)) return say(allStates(asked));

  const product = PRODUCTS.find(([words]) => words.test(asked));
  if (product) return say(oneProduct(asked, product, summary, companies));
  return say(everyone(asked, summary, companies));
}

const START = ["Who is highest for its size?", "Compare Chase and Citi", "Which states complain the most?"];

function smallTalk(asked: string): Answer | undefined {
  if (/^ (thanks|thank you|thx|great|cool|nice|ok|okay|bye|goodbye)\b.{0,12}$/.test(asked))
    return { text: "You're welcome. Ask another whenever you like." };
  if (/^ (hi|hello|hey|yo|good (morning|afternoon|evening))\b.{0,12}$/.test(asked))
    return { text: "Hello. Ask me about a bank, a state or a product.", next: START };
  if (/what can (you|i) (do|ask)|^ help|how does this work|what is this( site)?( about)?\W*$/.test(asked))
    return {
      text: "I look up answers in this site's numbers: how many complaints a bank gets, for its size, whether that is rising, what people complain about, how often they get money back, and how states compare. You can add a year, such as 2024.",
      next: START,
    };
  if (/who (are you|made|built|created|runs)|are you (an? )?(ai|bot|robot|human|real|person)/.test(asked))
    return {
      text: "I'm a lookup tool, not a person or a chatbot. I match your words to the numbers on this site, which Grishma Gajurel built from public federal data.",
      next: START,
    };
  return undefined;
}

const hasTopic = (text: string) =>
  Object.values(TOPIC).some((words) => words.test(text)) ||
  PRODUCTS.some(([words]) => words.test(text));

interface Time {
  /** The start of the matching months, such as "2025" or "2025-01". */
  prefix: string;
  name: string;
}

const MONTHS = "january february march april may june july august september october november december".split(" ");

/** A year, or a month with its year. "This year" questions are left to the usual answers. */
function findTime(asked: string): Time | undefined {
  const year = asked.match(/\b(20[0-3]\d)\b/)?.[1];
  if (!year) return undefined;
  const at = MONTHS.findIndex((name) => new RegExp(`\\b(${name}|${name.slice(0, 3)})\\b`).test(asked));
  if (at < 0) return { prefix: year, name: year };
  return {
    prefix: `${year}-${String(at + 1).padStart(2, "0")}`,
    name: month(`${year}-${String(at + 1).padStart(2, "0")}-01`),
  };
}

const during = (record: Companies[string] | undefined, when: Time) =>
  (record?.history ?? []).filter((m) => m.month.startsWith(when.prefix));

/** A full year against the year before, when both are complete. */
function againstYearBefore(records: Companies[string][], when: Time): string {
  if (when.prefix.length > 4) return "";
  const past: Time = { prefix: String(Number(when.prefix) - 1), name: "" };
  const full = (t: Time) => Math.max(0, ...records.map((r) => during(r, t).length)) === 12;
  if (!full(when) || !full(past)) return "";
  const sum = (t: Time) =>
    records.flatMap((r) => during(r, t)).reduce((s, m) => s + m.complaints, 0);
  return ` That is ${change((sum(when) / sum(past) - 1) * 100).toLowerCase()} from ${past.prefix}.`;
}

/** Says when a year is only partly in the data, so its total is not read as a full year. */
function coverage(months: number, when: Time): string {
  if (when.prefix.length > 4 || months === 12) return "";
  return ` Only ${months} ${months === 1 ? "month" : "months"} of ${when.name} ${months === 1 ? "is" : "are"} in the data.`;
}

function companyThen(name: string, when: Time, companies: Companies): Answer {
  const rows = during(companies[name], when);
  const links = [{ label: `${name}: full record`, href: companyLink(name) }];
  if (rows.length === 0) return { text: noSuchTime(when, companies), links };
  const total = rows.reduce((sum, m) => sum + m.complaints, 0);
  const jumps = rows.filter((m) => m.is_jump);
  const jumped =
    jumps.length === 0
      ? ""
      : rows.length === 1
        ? ` That was an unusual jump: ${whole(rows[0]!.expected)} were expected.`
        : ` ${jumps.length === 1 ? "One month was" : `${jumps.length} months were`} an unusual jump: ${jumps.map((m) => month(m.month)).join(", ")}.`;
  return {
    text: `${name} drew ${whole(total)} complaints in ${when.name}, leaving out credit reporting.${againstYearBefore([companies[name]!], when)}${jumped}${coverage(rows.length, when)}`,
    links,
    next: [`Is ${name} getting worse?`],
  };
}

function everyoneThen(when: Time, companies: Companies): Answer {
  const rows = Object.entries(companies)
    .map(([name, record]) => ({
      name,
      value: during(record, when).reduce((sum, m) => sum + m.complaints, 0),
    }))
    .filter((r) => r.value > 0)
    .sort((a, b) => b.value - a.value);
  if (rows.length === 0) return { text: noSuchTime(when, companies) };
  const total = rows.reduce((sum, r) => sum + r.value, 0);
  const months = Math.max(...Object.values(companies).map((c) => during(c, when).length));
  return {
    text: `The companies here drew ${whole(total)} complaints in ${when.name}, leaving out credit reporting.${againstYearBefore(Object.values(companies), when)}${coverage(months, when)} The most by count:`,
    rows: rows.slice(0, 5).map((r) => ({ ...r, label: whole(r.value) })),
    links: [{ label: "See it on the dashboard", href: dashboardLink("the-radar") }],
  };
}

function noSuchTime(when: Time, companies: Companies): string {
  const all = Object.values(companies)
    .flatMap((c) => c.history.map((m) => m.month))
    .sort();
  if (all.length === 0) return `There are no monthly numbers for ${when.name}.`;
  return `There are no numbers for ${when.name}. Monthly figures run from ${month(all[0]!)} to ${month(all.at(-1)!)}.`;
}

/** Longer names first, so "Bank of America" is not also read as another bank. */
export function findCompanies(asked: string, names: string[]): { found: string[]; rest: string } {
  const known = names
    .flatMap((name) => [name.toLowerCase(), ...(NICKNAMES[name] ?? [])].map((w) => ({ w, name })))
    .sort((a, b) => b.w.length - a.w.length);
  const found: { name: string; at: number }[] = [];
  let rest = asked;
  for (const { w, name } of known) {
    const at = rest.search(new RegExp(`(?<![a-z0-9])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![a-z0-9])`));
    if (at < 0) continue;
    rest = rest.slice(0, at) + " ".repeat(w.length) + rest.slice(at + w.length);
    if (!found.some((f) => f.name === name)) found.push({ name, at });
  }
  return { found: found.sort((a, b) => a.at - b.at).map((f) => f.name), rest };
}

/** A product in the middle of a sentence. */
function spoken(product: string): string {
  const plural: Record<string, string> = {
    "Credit card": "credit cards",
    Mortgage: "mortgages",
    "Checking or savings account": "checking or savings accounts",
    "Student loan": "student loans",
    "Vehicle loan or lease": "vehicle loans or leases",
    "Prepaid card": "prepaid cards",
    "Money transfer or virtual currency": "money transfers or virtual currency",
    "Payday, title or personal loan": "payday, title or personal loans",
  };
  return plural[product] ?? product.toLowerCase();
}

type State = (typeof dashboard.states)[number];

/** Longer names first, so "West Virginia" is not also read as Virginia. */
function findStates(question: string): State[] {
  const found = new Set<State>();
  let rest = question;
  for (const s of dashboard.states.toSorted((a, b) => b.name.length - a.name.length)) {
    const words = new RegExp(`\\b${s.name}\\b`, "i");
    if (!words.test(rest)) continue;
    found.add(s);
    rest = rest.replace(words, " ");
  }
  // Two capital letters, because "in", "or" and "me" are also words.
  for (const s of dashboard.states) if (new RegExp(`\\b${s.code}\\b`).test(rest)) found.add(s);
  return dashboard.states.filter((s) => found.has(s));
}

export function readsLikeComplaint(text: string): boolean {
  const letters = text.match(/\p{L}/gu)?.length ?? 0;
  const asks = /\?|^\s*(who|what|which|where|when|why|how|is|are|does|do|did|can|could|tell|show|list|compare|give|explain)\b/i;
  return letters >= 45 && /\b(i|i'm|i've|my|me|we|our)\b/i.test(text) && !asks.test(text);
}

/** Questions about the site itself: what the words mean, and what the data cannot say. */
function explain(
  asked: string,
  summary: Summary,
  names: string[],
  found: string[],
): Answer | undefined {
  const period = `${month(summary.period_start)} to ${month(summary.period_end)}`;
  if (/file a complaint|submit a complaint|make a complaint|how (do|can) i complain|report (a|my) bank/.test(asked))
    return {
      text: "Complain to the company first, because it can often fix things fastest. If that fails, file with the Consumer Financial Protection Bureau (CFPB). It sends your complaint to the company and tracks the reply.",
      links: [{ label: "File with the CFPB", href: "https://www.consumerfinance.gov/complaint/" }],
    };
  if (found.length > 0) return undefined;
  if (/should i|recommend|which bank is (best|safest)|best bank|safest bank|good bank|safe\b/.test(asked)) {
    const rows = ranked(summary, CHECKING, "size").slice(-5).reverse();
    return {
      text: "I can't recommend a bank: complaints say nothing about fees, rates or safety of your money. What I can show is who draws the fewest checking and savings complaints for its size, per $1 billion in deposits.",
      rows: rows.map((r) => ({ name: r.company, value: r.complaint_rate, label: rate(r.complaint_rate) })),
      next: ["Who gives money back most often?", "How is the ranking worked out?"],
    };
  }
  if (/how (is|are|do|does|did).*(calculat|work(ed)? out|rank|measur|adjust|comput|read)|for (its|their) size mean|what (is|does).*\brate\b.*mean|method/.test(asked))
    return {
      text: "Complaints in 12 months, divided by the company's size. Size is its deposits in billions of dollars, or for mortgages the number of home loans it made. Then companies are placed from the highest rate to the lowest. That way a huge bank is not ranked high only because it has more customers.",
      next: ["Who is highest for its size?", "Why is Bread Financial first?"],
    };
  if (/where.*(data|numbers|come from)|\bsources?\b/.test(asked))
    return {
      text: "Complaints come from the federal Consumer Financial Protection Bureau (CFPB). Bank size comes from the FDIC, home loans from federal mortgage records (HMDA), and population from the Census Bureau. All of it is public.",
    };
  if (/\bupdated?\b|how (old|recent|current)|(what|which) (time )?(period|dates?)/.test(asked))
    return {
      text: `The numbers cover complaints received from ${period}, compared with the 12 months before.`,
    };
  if (/\bproof|\bprove|\btrust\b|accurate|verified|reliable|\btrue\b|\bfair\b|wrongdoing/.test(asked))
    return {
      text: "Treat it as a reason to look closer, not as proof. A complaint is one customer's account, and the CFPB publishes it without checking every fact. Size is also only a rough measure: card lenders hold few deposits for their number of customers, so they rank high.",
      next: ["How is the ranking worked out?"],
    };
  if (/what (is|does) (the )?cfpb/.test(asked))
    return {
      text: "The Consumer Financial Protection Bureau, the federal agency that takes complaints about banks and lenders, sends them to the company and publishes them.",
    };
  if (/what (is|are|counts as|does).*(unusual|jump|spike)/.test(asked))
    return {
      text: "An unusual jump is a month with at least 1.5 times the expected number of complaints, and at least 50 more. The expected number is the middle of the three months before. News coverage or a letter many people share can cause one.",
      next: ["Which companies had unusual jumps?"],
    };
  if (/(how many|which|what|list).*(banks|companies|lenders) (are (covered|here|included|there|in)|do you|does this|is here|here|covered|included)|list (of |all )?(the )?(banks|companies|lenders)|(show|name) (me )?all (the )?(banks|companies)/.test(asked))
    return { text: `${names.length} banks and lenders are covered: ${names.join(", ")}.` };
  return undefined;
}

function oneCompany(asked: string, name: string, { summary, companies }: Facts): Answer {
  const record = companies[name] ?? { history: [], products: [] };
  const total = record.products.reduce((sum, p) => sum + p.complaints, 0);
  const reply = summary.responses.find((r) => r.company === name);
  const main = summary.rankings.find((r) => r.company === name && r.measure === ALL);
  const links = [{ label: `${name}: full record`, href: companyLink(name) }];
  const next = [
    `What do people complain about at ${name}?`,
    `Is ${name} getting worse?`,
    `How often does ${name} give money back?`,
  ];

  const product = PRODUCTS.find(([words]) => words.test(asked));
  if (product) {
    const row = record.products.find((p) => p.product === product[1]);
    const n = row?.complaints ?? 0;
    return {
      text: `${name} drew ${whole(n)} complaints about ${spoken(product[1])} in 12 months, ${percent(n, total)} of its total.`,
      links,
      next: next.slice(0, 2),
    };
  }
  if (TOPIC.fixes.test(asked) && reply) {
    const order = summary.responses.toSorted((a, b) => b.relief_pct - a.relief_pct);
    return {
      text: `${name} closed ${reply.relief_pct.toFixed(0)}% of complaints with money or another fix. That is ${ordinal(order.indexOf(reply) + 1)} of ${order.length} companies, where 1st gives fixes most often.`,
      links,
      next: ["Who gives money back most often?", next[0]!],
    };
  }
  if (TOPIC.replies.test(asked) && reply)
    return {
      text: `${name} answered ${share(reply.on_time_pct)} of complaints on time. The federal data does not say how many days a reply took.`,
      links,
      next: [next[2]!],
    };
  if (TOPIC.jumps.test(asked)) {
    const jumps = record.history.filter((m) => m.is_jump);
    const biggest = jumps.toSorted((a, b) => b.complaints / b.expected - a.complaints / a.expected);
    return {
      text:
        jumps.length === 0
          ? `${name} had no unusual jumps since ${month(record.history[0]?.month ?? summary.period_start)}.`
          : `${name} had ${jumps.length} unusual ${jumps.length === 1 ? "jump" : "jumps"} since ${month(record.history[0]!.month)}. ${jumps.length > 1 ? "These stood out most" : "It was this one"}, against the number expected:`,
      rows: biggest.slice(0, 4).map((m) => ({
        name: month(m.month),
        value: m.complaints,
        label: `${whole(m.complaints)} (expected ${whole(m.expected)})`,
      })),
      links,
    };
  }
  if (TOPIC.about.test(asked) && !TOPIC.trend.test(asked.replace("year", ""))) {
    const why = main?.rank != null && /\bwhy\b/.test(asked);
    const card = record.products[0]?.product === "Credit card" && why;
    return {
      text: `${why ? "The data shows what people complain about, not why it happens. " : ""}Most complaints about ${name} are about ${record.products[0] ? spoken(record.products[0].product) : "nothing recorded"}.${card ? " It also helps to know that card lenders hold few deposits for their number of customers, which raises their rate." : ""}`,
      rows: record.products
        .slice(0, 5)
        .map((p) => ({ name: p.product, value: p.complaints, label: percent(p.complaints, total) })),
      links,
      next: [next[1]!, next[2]!],
    };
  }
  if (TOPIC.trend.test(asked)) return trend(name, summary, record, links, next);

  // Mortgage lenders hold no deposits, so their place comes from the mortgage measure.
  const measure = MEASURES.find(({ id }) => place(ranked(summary, id, "size"), name) > 0);
  let standing = `It is not ranked for its size: ${lowerFirst(main?.not_ranked_reason ?? "there is no size figure for it")}.`;
  if (measure) {
    const bySize = ranked(summary, measure.id, "size");
    const byCount = ranked(summary, measure.id, "count");
    const row = bySize.find((r) => r.company === name)!;
    const kind = measure.id === ALL ? "" : ` on ${measure.name.toLowerCase()}`;
    standing = `That is ${ordinal(place(byCount, name))} by count but ${ordinal(place(bySize, name))} of ${bySize.length} for its size${kind}, at ${rate(row.complaint_rate)} ${measure.rateUnit}. 1st means the most complaints.`;
  }
  return { text: `${name} drew ${whole(total)} complaints in 12 months. ${standing}`, links, next };
}

/** Better or worse than a year ago: by rate where the company is ranked, otherwise by count. */
function trend(
  name: string,
  summary: Summary,
  record: Companies[string],
  links: Answer["links"],
  next: string[],
): Answer {
  const ask = [`Did ${name} have unusual jumps?`, next[0]!];
  for (const { id, complaints, name: kind } of MEASURES) {
    const rows = ranked(summary, id, "size").filter((r) => r.rate_change_pct !== null);
    const row = rows.find((r) => r.company === name);
    if (!row) continue;
    const middle = rows.map((r) => r.rate_change_pct!).sort((a, b) => a - b)[rows.length >> 1]!;
    const moved = change(row.rate_change_pct).toLowerCase();
    const count = (row.complaints / row.prior_complaints - 1) * 100;
    const gap = count - row.rate_change_pct!;
    const grew = gap > 5 ? ", but the company also grew" : gap < -5 ? ", but the company also shrank" : "";
    const verdict =
      moved === "no change"
        ? `About the same. ${name}'s rate of ${complaints} for its size did not change`
        : `${row.rate_change_pct! > 0 ? "Yes, it drew more" : "No, it drew fewer"} ${complaints} for its size. ${name}'s rate is ${moved}`;
    return {
      text: `${verdict} from the year before. The number went from ${whole(row.prior_complaints)} to ${whole(row.complaints)}${grew}. The middle company ${id === ALL ? "" : `on ${kind.toLowerCase()} `}is ${change(middle).toLowerCase()}, so compare it with that.${row.has_spike_month ? " One unusual month plays a large part." : ""}`,
      links,
      next: ask,
    };
  }
  const sum = (rows: Companies[string]["history"]) => rows.reduce((s, m) => s + m.complaints, 0);
  const [now, was] = [sum(record.history.slice(-12)), sum(record.history.slice(-24, -12))];
  if (!was) return { text: `There is not enough history to say whether ${name} is changing.`, links };
  return {
    text: `By count, ${now > was ? "yes" : "no"}: ${name} drew ${whole(now)} complaints in the latest 12 months, against ${whole(was)} in the 12 before (${change((now / was - 1) * 100).toLowerCase()}), leaving out credit reporting. It has no ranking for its size.`,
    links,
    next: ask,
  };
}

function compare(asked: string, names: string[], { summary, companies }: Facts): Answer {
  const links = [{ label: "See them side by side", href: compareLink(names) }];
  if (TOPIC.fixes.test(asked) || TOPIC.replies.test(asked)) {
    const fixes = TOPIC.fixes.test(asked);
    const rows = names
      .flatMap((n) => summary.responses.find((r) => r.company === n) ?? [])
      .map((r) => ({
        name: r.company,
        value: fixes ? r.relief_pct : r.on_time_pct,
        label: fixes ? `${r.relief_pct.toFixed(0)}%` : share(r.on_time_pct),
      }));
    return {
      text: fixes
        ? "Share of complaints closed with money or another fix:"
        : "Share of complaints answered on time:",
      rows,
      links,
    };
  }
  const everyoneIn = ({ id }: { id: MeasureId }) =>
    names.every((n) => place(ranked(summary, id, "size"), n) > 0);
  const measure = /\bmortgage|home loan/.test(asked)
    ? MORTGAGE
    : /checking|saving|everyday/.test(asked)
      ? CHECKING
      : (MEASURES.find(everyoneIn)?.id ?? ALL);
  const { rateUnit } = MEASURES.find((m) => m.id === measure)!;
  const order = ranked(summary, measure, "size");
  const rows = names
    .flatMap((n) => order.find((r) => r.company === n) ?? [])
    .sort((a, b) => b.complaint_rate - a.complaint_rate);
  const missing = names.filter((n) => !rows.some((r) => r.company === n));
  if (rows.length < 2)
    return {
      text: `I can't compare them for their size, because ${missing.join(" and ")} ${missing.length > 1 ? "have" : "has"} no rank on this measure. By count: ${names.map((n) => `${n} ${whole((companies[n]?.products ?? []).reduce((s, p) => s + p.complaints, 0))}`).join(", ")}.`,
      links,
    };
  const [high, low] = [rows[0]!, rows.at(-1)!];
  return {
    text: `${high.company} draws more ${{ [ALL]: "complaints", [CHECKING]: "checking and savings complaints", [MORTGAGE]: "mortgage complaints" }[measure]} for its size: ${times(high.complaint_rate / low.complaint_rate)} the rate of ${low.company}. These are complaints ${rateUnit}.${missing.length ? ` ${missing.join(" and ")} is not ranked here.` : ""}`,
    rows: rows.map((r) => ({ name: r.company, value: r.complaint_rate, label: rate(r.complaint_rate) })),
    links,
    next: ["Which of these gives money back more often?"],
  };
}

function oneState(state: State): Answer {
  const at = dashboard.states.indexOf(state) + 1;
  return {
    text: `${state.name} files ${whole(state.rate)} complaints per 100,000 people, ${ordinal(at)} of ${dashboard.states.length} (with DC and Puerto Rico). That is ${change(state.change).toLowerCase()} from the year before. It counts every company and leaves out credit reporting.`,
    links: [{ label: "See the map", href: dashboardLink("what-and-where") }],
    next: ["Which states complain the most?", "Where did complaints grow fastest?"],
  };
}

function someStates(states: State[]): Answer {
  const [high, low] = [states[0]!, states.at(-1)!];
  return {
    text: `${high.name} files more: ${whole(high.rate)} complaints per 100,000 people, against ${whole(low.rate)} in ${low.name}. This counts every company and leaves out credit reporting.`,
    rows: states.map((s) => ({ name: s.name, value: s.rate, label: whole(s.rate) })),
    links: [{ label: "See the map", href: dashboardLink("what-and-where") }],
  };
}

function allStates(asked: string): Answer {
  const growth = /grow|grew|rise|rising|increas|fastest|worse/.test(asked);
  const low = /least|fewest|lowest|best/.test(asked);
  const order = growth
    ? dashboard.states.toSorted((a, b) => b.change - a.change)
    : dashboard.states.slice();
  const rows = (low ? order.reverse() : order).slice(0, 5);
  return {
    text: growth
      ? "Complaints grew fastest in these states, against the year before:"
      : `These states file the ${low ? "fewest" : "most"} complaints per 100,000 people. ${low ? "A low number can also mean fewer people know where to complain." : "Credit reporting is left out."}`,
    rows: rows.map((s) =>
      growth
        ? { name: s.name, value: s.change, label: `+${Math.round(s.change)}%` }
        : { name: s.name, value: s.rate, label: whole(s.rate) },
    ),
    links: [{ label: "See the map", href: dashboardLink("what-and-where") }],
    next: ["How does Texas compare?", "Where did complaints grow fastest?"],
  };
}

function oneProduct(
  asked: string,
  [, name, national]: (typeof PRODUCTS)[number],
  summary: Summary,
  companies: Companies,
): Answer {
  const measure = name === "Mortgage" ? MORTGAGE : name.startsWith("Checking") ? CHECKING : null;
  if (measure) {
    const low = /best|least|fewest|lowest/.test(asked);
    const order = ranked(summary, measure, "size");
    const rows = (low ? order.slice().reverse() : order).slice(0, 5);
    const { rateUnit } = MEASURES.find((m) => m.id === measure)!;
    return {
      text: `${low ? "Fewest" : "Most"} ${name === "Mortgage" ? "mortgage" : "checking and savings"} complaints for their size, ${rateUnit}:`,
      rows: rows.map((r) => ({ name: r.company, value: r.complaint_rate, label: rate(r.complaint_rate) })),
      links: rows[0] && [{ label: `${rows[0].company}: full record`, href: companyLink(rows[0].company) }],
      next: ["How is the ranking worked out?"],
    };
  }
  const country = dashboard.products.find((p) => p.name === national);
  const rows = Object.entries(companies)
    .map(([company, record]) => ({
      name: company,
      value: record.products.find((p) => p.product === name)?.complaints ?? 0,
    }))
    .sort((a, b) => b.value - a.value)
    .slice(0, 5);
  return {
    text: `${/\bbest\b|should i/.test(asked) ? "I can't say which is best: complaints say nothing about rates or fees. " : ""}${country ? `Nationwide, ${name.toLowerCase()} complaints are ${change(country.change).toLowerCase()} from the year before, at ${whole(country.rate)} per 100,000 people. ` : ""}These companies draw the most by count. It is not adjusted for size, so big names come first:`,
    rows: rows.map((r) => ({ ...r, label: whole(r.value) })),
    links: [{ label: "See what people report", href: dashboardLink("who-fixes-it") }],
  };
}

/** Questions about all companies at once: who is highest, lowest, rising or replying. */
function everyone(asked: string, summary: Summary, companies: Companies): Answer {
  const wanted = Number(asked.match(/\btop (\d+)/)?.[1] ?? 5);
  const top = Math.min(Math.max(wanted, 1), 10);
  const best = /\bbest\b|\bgood\b/.test(asked);
  const worst = /\bworst\b|\bbad\b/.test(asked);
  const fewest = /least|fewest|lowest|smallest|rarely|never/.test(asked);

  if (TOPIC.fixes.test(asked) || (TOPIC.replies.test(asked) && !TOPIC.trend.test(asked))) {
    const fixes = TOPIC.fixes.test(asked);
    const value = (r: Summary["responses"][number]) => (fixes ? r.relief_pct : r.on_time_pct);
    const low = worst || fewest || /\blate\b|\bslow/.test(asked);
    const rows = summary.responses
      .toSorted((a, b) => (low ? value(a) - value(b) : value(b) - value(a)))
      .slice(0, top);
    return {
      text: fixes
        ? `These companies closed the ${low ? "smallest" : "largest"} share of complaints with money or another fix:`
        : low
          ? "Nearly everyone replies on time. These had the lowest share:"
          : "Most companies answer almost every complaint on time, so this hardly tells them apart. The highest:",
      rows: rows.map((r) => ({
        name: r.company,
        value: value(r),
        label: fixes ? `${r.relief_pct.toFixed(0)}%` : share(r.on_time_pct),
      })),
      links: [{ label: "See all companies", href: dashboardLink("who-fixes-it") }],
      next: [fixes ? "Who gives money back least often?" : "Who gives money back most often?"],
    };
  }
  if (TOPIC.jumps.test(asked)) {
    const rows = Object.entries(companies)
      .map(([name, c]) => ({ name, value: c.history.filter((m) => m.is_jump).length }))
      .filter((r) => r.value > 0)
      .sort((a, b) => b.value - a.value)
      .slice(0, top);
    return {
      text: "Months with an unusual jump in the last five years:",
      rows: rows.map((r) => ({ ...r, label: String(r.value) })),
      links: [{ label: "See it on the dashboard", href: dashboardLink("the-radar") }],
      next: ["What counts as an unusual jump?"],
    };
  }
  const ranking = /bank|compan|lender|who\b|which|\btop\b|worst|best|highest|lowest|most|least|fewest/;
  if (TOPIC.trend.test(asked)) {
    const rows = ranked(summary, ALL, "size").filter((r) => r.rate_change_pct !== null);
    const rising = rows.filter((r) => r.rate_change_pct! > 0);
    const down = /improv|better|fall|fell|drop|decreas|going down/.test(asked) || best;
    const shown = rows
      .toSorted((a, b) =>
        down ? a.rate_change_pct! - b.rate_change_pct! : b.rate_change_pct! - a.rate_change_pct!,
      )
      .filter((r) => !down || r.rate_change_pct! < 0)
      .slice(0, top);
    return {
      text: `${/\bwhy\b/.test(asked) ? "The data shows that complaints are rising, not why. " : ""}For their size, ${rising.length} of ${rows.length} companies drew more complaints than a year ago. ${down ? "These fell:" : "These rose fastest:"}`,
      rows: shown.map((r) => ({
        name: r.company,
        value: Math.abs(r.rate_change_pct!),
        label: change(r.rate_change_pct),
      })),
      links: [{ label: "See who is getting worse", href: dashboardLink("the-radar") }],
      next: ["Which states grew fastest?", "Which companies had unusual jumps?"],
    };
  }
  if (ranking.test(asked) && (/complain|problem|size|rate|worst|best|highest|lowest|\btop\b|first|rank/.test(asked))) {
    const count = TOPIC.count.test(asked) || /most complaints?\b(?!.*size)/.test(asked);
    const order = ranked(summary, ALL, count ? "count" : "size");
    const low = best || fewest;
    const rows = (low ? order.slice().reverse() : order).slice(0, top);
    return {
      text: count
        ? `By simple count, these draw the ${low ? "fewest" : "most"} complaints. Big banks come first partly because they have more customers:`
        : `For their size, these draw the ${low ? "fewest" : "most"} complaints per $1 billion in deposits.${low ? "" : " Card lenders rank high partly because they hold few deposits."}`,
      rows: rows.map((r) => ({
        name: r.company,
        value: count ? r.complaints : r.complaint_rate,
        label: count ? whole(r.complaints) : rate(r.complaint_rate),
      })),
      links: rows[0] && [{ label: `${rows[0].company}: full record`, href: companyLink(rows[0].company) }],
      next: [count ? "Who is highest for its size?" : "Who has the most complaints by count?", "How is the ranking worked out?"],
    };
  }
  if (TOPIC.count.test(asked)) {
    const all = Object.values(companies)
      .flatMap((c) => c.products)
      .reduce((sum, p) => sum + p.complaints, 0);
    const country = dashboard.products.reduce((sum, p) => sum + p.complaints, 0);
    return {
      text: `The ${Object.keys(companies).length} companies here drew ${whole(all)} complaints in 12 months. Across every company in the country there were ${whole(country)}, leaving out credit reporting, which is far larger.`,
      next: ["Who has the most complaints by count?", "What do people complain about?"],
    };
  }
  if (TOPIC.about.test(asked))
    return {
      text: "Across the country, leaving out credit reporting, people complain most about these. Numbers are per 100,000 people:",
      rows: dashboard.products.slice(0, 5).map((p) => ({ name: p.name, value: p.rate, label: whole(p.rate) })),
      links: [{ label: "See what people report", href: dashboardLink("who-fixes-it") }],
    };
  return {
    text: "I can't answer that from this data. I know 29 banks and lenders, the states, and products such as credit cards and mortgages: how many complaints, for what size, whether they are rising, and how they were closed. Try one of these:",
    next: ["Who is highest for its size?", "Compare Chase and Citi", "Which states complain the most?"],
  };
}

const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

function percent(part: number, total: number): string {
  if (!total) return "0%";
  const pct = (part / total) * 100;
  return pct > 0 && pct < 1 ? "under 1%" : `${Math.round(pct)}%`;
}

function times(ratio: number): string {
  return ratio < 1.1 ? "about the same as" : `${ratio.toFixed(1)} times`;
}
