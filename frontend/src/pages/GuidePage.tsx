import { Link } from "react-router-dom";
import { Icon, PRODUCT } from "../components/brand";
import { Notice, Page, Section, Tabs } from "../components/ui";
import { instrumentColor, instrumentName } from "../format";
import { groups } from "../shell";
import type { Instrument } from "../api";

const flow: [string, string, string, string][] = [
  ["See demand", "The Opportunity radar shows where and when demand is expected to outrun supply.", "/radar", "Open radar"],
  ["Plan a budget", "Give the Allocator the most you will commit. It picks what to buy, how much, on which terms and at what price.", "/allocator", "Open allocator"],
  ["Negotiate", "The Supplier desk compares contract terms, scores a supplier's offer and writes a brief.", "/supplier", "Open supplier desk"],
  ["Decide", "Open a position, read the evidence, then approve, override or reject with a reason.", "/", "Open dashboard"],
  ["Watch", "The Position monitor compares bookings with what was expected and flags release dates.", "/monitor", "Open monitor"],
  ["Check", "Season replay and Model lab show how well the method does. The Decision ledger keeps the history.", "/replay", "Open replay"],
];

const roles: [string, string][] = [
  ["Viewer", "Opens the screens and reads. Cannot plan a budget, upload data or record decisions."],
  ["Buyer", "Everything a viewer can, plus building plans in the Allocator and uploading data."],
  ["Approver", "Everything a buyer can, plus recording decisions and switching the platform to an uploaded dataset."],
];

const engine: [string, string][] = [
  ["Forecast demand", "For each night or departure it forecasts a low, middle and high figure, not a single number. Refused requests are counted too, so a sold-out night does not look like low demand."],
  ["Try many futures", "It draws 200 possible versions of demand, in which nearby nights and products move together."],
  ["Value each choice", "Each contract, quantity and price is tested on those same futures. The result is the profit on top of simply selling on free sale, after release rules."],
  ["Choose within budget", "An optimiser picks the set that earns the most without spending over your budget, within a limit on the loss in bad cases."],
  ["Follow up", "Bookings to date are compared with the expected range, so slow positions and release dates surface early."],
  ["Keep a person in charge", "Nothing is bought by the platform. An approver records each decision with a reason."],
];

const screens: Record<string, { what: string; how: string }> = {
  "/": { what: "The day's summary: next release date, positions that need action, profit and capital.",
    how: "Filter by destination at the top. Use the status buttons above the positions table, and click a name to open that position." },
  "/monitor": { what: "Bookings on every held position against the range expected by now.",
    how: "Start with “Release due”, then “Behind”. Search, filter by destination, or export to a spreadsheet." },
  "/contracts": { what: "Every commitment: terms, money at stake, units sold and whether they can still be returned.",
    how: "Filter by release status or terms. “By destination” shows where the capital sits. “Direct contract candidates” appears when the model engine is running." },
  "/radar": { what: "A week-by-week map of demand divided by supply. Above 1.00 means a shortage.",
    how: "Switch between Hotels and Air. Point at a square for its figures." },
  "/allocator": { what: "Builds the most profitable buying plan that stays within your budget.",
    how: "Type a budget in lakh, drag the slider or pick a preset. Change it again to see what was added or dropped. Needs buyer or approver." },
  "/disruption": { what: "Tests what an event (strike, storm, festival) would do to held positions.",
    how: "Choose a destination, dates and the change in demand, or start from the event library. Each position gets Release, Hold or Resell with the reason." },
  "/pricing": { what: "Expected units sold and profit at each selling price for one position.",
    how: "Choose a position. The recommended price is highlighted; the range shows how uncertain the profit is." },
  "/fares": { what: "Where US market air fares are heading over the next seven days, to judge whether to lock seats now.",
    how: "Choose a route. This uses public US fare data, not your positions." },
  "/supplier": { what: "Help for the talk with a supplier.",
    how: "Choose a position, then work through the tabs: compare terms, test the supplier's offer, read the negotiation brief (target price, walk-away price, what to ask for)." },
  "/replay": { what: "Several buying methods run through the same modelled season, side by side.",
    how: "Switch between profit, unsold units and capital. It compares methods; it does not forecast your results." },
  "/models": { what: "Which forecast is used for each job and why, and how accurate past forecasts were.",
    how: "Pick a task on the left. The other tabs hold the track record, ideas that were tested and the rule for choosing." },
  "/ledger": { what: "Every approval, override and rejection, linked so that later edits are detected.",
    how: "Search by position, person or reason. “Verify chain” checks that nothing was changed." },
  "/data": { what: "Upload your own bookings and supplier terms in place of the modelled market.",
    how: "Upload a CSV or Parquet file (rupees, up to 50 MB). Fix any rows it lists. An approver then presses Rebuild." },
};

const contracts: [Instrument, string][] = [
  ["free_sale", "Nothing bought in advance. Rooms or seats are sold from whatever the supplier has open. Always a valid choice."],
  ["releasable_allotment", "Units held for you. Unsold ones can be returned until the release date."],
  ["guaranteed_block", "Units you pay for whether or not they sell."],
  ["air_series", "Seats taken across a series of departures, on series-fare terms."],
  ["direct_contract", "A contract straight with the hotel, with a minimum number of units paid for."],
];

const words: [string, string][] = [
  ["Position", "One thing you could buy or have bought: a product for one travel week."],
  ["Unit", "One room for one night, or one seat on one departure."],
  ["Capital", "The money committed to a position."],
  ["Extra profit", "Expected profit above what free sale would have earned."],
  ["Worst 5% (CVaR95)", "The average loss across the worst 5 in 100 outcomes. A negative loss means still a profit."],
  ["Release date", "The last day to return unsold units. “Release due” means it is within 14 days."],
  ["Behind, on track, ahead", "Bookings so far are below, inside or above the range expected by now."],
  ["Low, median, high demand", "Actual demand should fall below the low figure 1 time in 10, and above the high figure 1 time in 10."],
  ["Cannot recommend", "Information needed for a recommendation is missing. The position page says what."],
  ["L, Cr", "Lakh (₹1,00,000) and crore (₹1,00,00,000)."],
];

const tags: [string, string, string][] = [
  ["", "MODELLED", "A simulated market: demand and contract terms are assumed."],
  ["tag-uploaded", "UPLOADED", "Built on files you uploaded."],
  ["tag-real-data", "REAL DATA", "Built on public real-world data."],
  ["tag-sample", "SAMPLE", "Hand-written example figures, not model output."],
];

function Start() {
  return (
    <>
      <section className="answer">
        <div>
          <small>What {PRODUCT} is for</small>
          <h2>Decide what to buy in advance, how much and on what terms</h2>
          <p>Buying hotel rooms and flight seats early can earn more than waiting, but unsold units cost money. {PRODUCT} treats each purchase as an investment: what it can earn, what it can lose, and until when you can get out.</p>
        </div>
      </section>
      <div className="steps">
        {flow.map(([title, text, to, link], i) => (
          <article key={title}>
            <span>{i + 1}</span><h3>{title}</h3><p>{text}</p>
            <Link to={to}>{link}</Link>
          </article>
        ))}
      </div>
      <Section title="What each role can do" note="Your role is shown under your name, top right.">
        <table className="plain"><tbody>
          {roles.map(([role, can]) => <tr key={role}><td><b>{role}</b></td><td>{can}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Find things quickly">
        <p>Press <kbd>⌘</kbd> <kbd>K</kbd> (<kbd>Ctrl</kbd> <kbd>K</kbd> on Windows) to jump to any screen or position. The bell at the top opens release decisions that are due.</p>
      </Section>
    </>
  );
}

function Screens() {
  return (
    <>
      {groups.map((g) => {
        const links = g.links.filter(([to]) => screens[to]);
        if (!links.length) return null;
        return (
          <Section key={g.title} flush title={g.title}>
            <ul className="guide-screens">
              {links.map(([to, label, icon]) => (
                <li key={to}>
                  <Link to={to}><span className="chip-icon"><Icon name={icon} /></span>{label}</Link>
                  <div><p>{screens[to].what}</p><p className="muted">{screens[to].how}</p></div>
                </li>
              ))}
            </ul>
          </Section>
        );
      })}
    </>
  );
}

function HowItWorks() {
  return (
    <>
      <div className="steps">
        {engine.map(([title, text], i) => (
          <article key={title}><span>{i + 1}</span><h3>{title}</h3><p>{text}</p></article>
        ))}
      </div>
      <Section title="Where the numbers come from" note="Look for these tags beside results.">
        <table className="plain"><tbody>
          {tags.map(([style, tag, meaning]) => <tr key={tag}><td><span className={`tag ${style}`}>{tag}</span></td><td>{meaning}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="What to keep in mind">
        <ul className="reasons">
          <li>Nothing in the platform is TBO data.</li>
          <li>Results on the modelled market show how methods compare. They do not promise what you will earn.</li>
          <li>The loss limit is a screening rule. It has not been shown to reduce risk: in the markets tested, the most profitable plan already had the best worst case.</li>
          <li>Re-planning every week and using agent demand pledges were both tested. Neither gave a clear gain, so neither is used.</li>
        </ul>
      </Section>
    </>
  );
}

function Words() {
  return (
    <>
      <Section title="Contract terms">
        <table className="plain"><tbody>
          {contracts.map(([key, text]) => (
            <tr key={key}><td><span className="terms"><i style={{ background: instrumentColor[key] }} />{instrumentName[key]}</span></td><td>{text}</td></tr>
          ))}
        </tbody></table>
      </Section>
      <Section title="Words used on the screens">
        <table className="plain"><tbody>
          {words.map(([word, meaning]) => <tr key={word}><td><b>{word}</b></td><td>{meaning}</td></tr>)}
        </tbody></table>
      </Section>
    </>
  );
}

export function GuidePage() {
  return (
    <Page title="Guide" lead="How to use the platform, and how it reaches its answers.">
      <Tabs label="Guide" tabs={[
        { key: "start", label: "Start here", content: <Start /> },
        { key: "screens", label: "Every screen", content: <Screens /> },
        { key: "how", label: "How it works", content: <HowItWorks /> },
        { key: "words", label: "Words used", content: <Words /> },
      ]} />
      <Notice>Your sign-in lasts 12 hours. After 5 wrong passwords, sign-in pauses for 15 minutes.</Notice>
    </Page>
  );
}
