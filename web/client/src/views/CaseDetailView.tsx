// Case Detail, the selected FIR's fields, and the people it names with what
// the network analysis says about each, which makes the tab a way into the
// graph rather than a dead end.

import { useCaseDetail } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";
import type { CaseDetail } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { Button, ErrorLine, Loading, SectionLabel } from "../ui/Page";

type Field = CaseDetail["fields"][number];
type Person = CaseDetail["people"][number];

// Weighted, not equal: a name and a list of FIRs need room, a link count
// does not.
const PEOPLE_COLUMNS: Column<Person>[] = [
  { header: "Name", weight: 26, text: (p) => p.name },
  { header: "Role in case", weight: 20, text: (p) => p.role },
  { header: "Network role", weight: 20, text: (p) => p.network_role },
  { header: "Links", weight: 10, text: (p) => String(p.degree), mono: true, align: "right" },
  { header: "Other FIRs", weight: 24, text: (p) => p.other_firs, mono: true },
];

export function CaseDetailView() {
  const fir = useApp((s) => s.currentCase);
  const detail = useCaseDetail(fir);
  const data = fir ? detail.data : undefined;
  const record = data?.case;
  const where = record
    ? [record.police_station, record.district, record.year].filter(Boolean).join(" · ")
    : "";

  return (
    <div className="case-detail">
      <header className="case-head">
        <div className="case-title">
          {fir ? (
            <h2>FIR <span className="mono">{fir}</span></h2>
          ) : (
            <h2 className="none">No case selected</h2>
          )}
          <p className="case-where">
            {fir ? where || "\u00a0" : "Select a case in the navigator to see its fields."}
          </p>
        </div>
        <div className="case-actions">
          <Button disabled={!data?.has_source} onClick={() => void a.viewCaseSource(fir)}>
            View Source Document
          </Button>
          <Button primary disabled={!data} onClick={a.editCurrentCase}>Edit Case</Button>
        </div>
      </header>
      {detail.isError && <ErrorLine error={detail.error} />}
      {fir && !data && !detail.isError && <Loading what="the case" />}

      {data && (
        <>
          <SectionLabel>Case fields</SectionLabel>
          <FieldGrid fields={data.fields} />
          <SectionLabel>People named in this case</SectionLabel>
          <DataTable label="People named in this case" columns={PEOPLE_COLUMNS}
            rows={data.people} rowKey={(p) => p.name} height="fill"
            className="case-people"
            empty="No people are named in this case."
            onRowClick={(p) => a.inspect(p.canonical_name)}
            onRowDoubleClick={(p) => a.openProfile(p.canonical_name)} />
        </>
      )}
    </div>
  );
}

/**
 * The fields as a spec sheet: label over value, as many columns as the width
 * allows. A field the case leaves blank says so rather than leaving a hole.
 */
function FieldGrid({ fields }: { fields: Field[] }) {
  return (
    <dl className="case-fields field-grid" aria-label="Case fields">
      {fields.map((f) => (
        <div key={f.label} className="field">
          <dt className="cap">{f.label}</dt>
          <dd className={[f.mono ? "mono" : "", f.value ? "" : "blank"].filter(Boolean).join(" ") || undefined}>
            {f.value || "Not recorded"}
          </dd>
        </div>
      ))}
    </dl>
  );
}
