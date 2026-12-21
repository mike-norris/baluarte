import { Card, Check, help, SeveritySelect } from "./AccessRules";
import {
  driftLabels,
  drifts,
  featureLabels,
  features,
  offGitHubFeaturesRule,
  offLabelsRule,
  type BaselineForm,
  type RuleKey,
} from "./yaml";

function toggled<T>(chosen: readonly T[], value: T, on: boolean): T[] {
  return on ? [...chosen, value] : chosen.filter((item) => item !== value);
}

/** The label taxonomy and GitHub repository rules: off unless added, each with its own card. */
export function OtherRules({
  form,
  onChange,
  added = [],
}: {
  form: BaselineForm;
  onChange: (form: BaselineForm) => void;
  /** Rules switched on by "Add recommended rules". */
  added?: readonly RuleKey[];
}) {
  const { labels, githubFeatures } = form;
  const add: { label: string; on: () => void }[] = [];
  if (!labels.enabled) {
    add.push({
      label: "Add rule: labels follow the taxonomy",
      on: () => {
        onChange({ ...form, labels: { ...offLabelsRule(), enabled: true } });
      },
    });
  }
  if (!githubFeatures.enabled) {
    add.push({
      label: "Add rule: GitHub security features on",
      on: () => {
        onChange({ ...form, githubFeatures: { ...offGitHubFeaturesRule(), enabled: true } });
      },
    });
  }

  return (
    <>
      {labels.enabled && (
        <Card
          label="Labels rule"
          added={added.includes("labels")}
          title="Labels follow the label taxonomy"
          onRemove={() => {
            onChange({ ...form, labels: offLabelsRule() });
          }}
        >
          <p className={help}>
            A project fails when its labels, or those of a group above it, differ from the label
            taxonomy in force. Labels that could not be read always count.
          </p>
          <fieldset className="stack-2">
            <legend className="fw-medium fs-base">Don&apos;t count</legend>
            {drifts.map((drift) => (
              <Check
                key={drift}
                checked={labels.ignore.includes(drift)}
                onChange={(checked) => {
                  onChange({
                    ...form,
                    labels: { ...labels, ignore: toggled(labels.ignore, drift, checked) },
                  });
                }}
              >
                {driftLabels[drift]}
              </Check>
            ))}
          </fieldset>
          <SeveritySelect
            value={labels.severity}
            onChange={(severity) => {
              onChange({ ...form, labels: { ...labels, severity } });
            }}
          />
        </Card>
      )}

      {githubFeatures.enabled && (
        <Card
          label="GitHub security features rule"
          added={added.includes("githubFeatures")}
          title="GitHub repositories have security features on"
          onRemove={() => {
            onChange({ ...form, githubFeatures: offGitHubFeaturesRule() });
          }}
        >
          <p className={help}>
            Judged on GitHub connections only. Code scanning counts when the default branch has a
            code scanning analysis.
          </p>
          <fieldset className="stack-2">
            <legend className="fw-medium fs-base">Must be on</legend>
            {features.map((feature) => (
              <Check
                key={feature}
                checked={githubFeatures.features.includes(feature)}
                onChange={(checked) => {
                  onChange({
                    ...form,
                    githubFeatures: {
                      ...githubFeatures,
                      features: toggled(githubFeatures.features, feature, checked),
                    },
                  });
                }}
              >
                {featureLabels[feature]}
              </Check>
            ))}
          </fieldset>
          <SeveritySelect
            value={githubFeatures.severity}
            onChange={(severity) => {
              onChange({ ...form, githubFeatures: { ...githubFeatures, severity } });
            }}
          />
        </Card>
      )}

      {add.length > 0 && (
        <div className="d-flex flex-wrap gap-2">
          {add.map((button) => (
            <button key={button.label} type="button" onClick={button.on} className="btn">
              {button.label}
            </button>
          ))}
        </div>
      )}
    </>
  );
}
