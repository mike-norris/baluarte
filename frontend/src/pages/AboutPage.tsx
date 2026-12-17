import { IconBrandGithub, IconBrandLinkedin, IconMail, IconMapPin } from "@tabler/icons-react";

import { BrandMark, COMPANY } from "../components/BrandMark";
import { PageHeader } from "../ui/PageHeader";
import { Icon } from "../ui/Icon";

export function AboutPage() {
  return (
    <section aria-labelledby="page-title">
      <PageHeader title="About Baluarte" />
      <div className="row row-cards">
        <div className="col-lg-6">
          <div className="card">
            <div className="card-body">
              <div className="d-flex align-items-center gap-3 mb-3">
                <BrandMark size={56} />
                <div>
                  <h2 className="h3 mb-0">Baluarte</h2>
                  <p className="text-secondary mb-0">Defend the Standard. Prove the Trust.</p>
                </div>
              </div>
              <p>
                A self-hosted, open-source platform for security governance, compliance evidence,
                portfolio planning, time tracking and labor cost reporting on GitLab and GitHub.
                Licensed under the Mozilla Public License 2.0.
              </p>
              <a href="https://github.com/mike-norris/baluarte" target="_blank" rel="noreferrer">
                Source code
              </a>
            </div>
          </div>
        </div>
        <div className="col-lg-6">
          <div className="card">
            <div className="card-body">
              <h2 className="h3">{COMPANY}</h2>
              <p className="text-secondary">Baluarte is developed by {COMPANY}.</p>
              <ul className="list-unstyled mb-3">
                <li className="mb-2">
                  <Icon icon={IconMapPin} size="sm" className="me-2" />
                  Acworth, GA
                </li>
                <li>
                  <Icon icon={IconMail} size="sm" className="me-2" />
                  <a href="mailto:openrangelabs@outlook.com">openrangelabs@outlook.com</a>
                </li>
              </ul>
              <h3 className="h4">Mike Norris</h3>
              <ul className="list-unstyled mb-0">
                <li className="mb-2">
                  <Icon icon={IconBrandGithub} size="sm" className="me-2" />
                  <a href="https://github.com/mike-norris" target="_blank" rel="noreferrer">
                    GitHub
                  </a>
                </li>
                <li>
                  <Icon icon={IconBrandLinkedin} size="sm" className="me-2" />
                  <a
                    href="https://www.linkedin.com/in/mikednorris"
                    target="_blank"
                    rel="noreferrer"
                  >
                    LinkedIn
                  </a>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
