import Image from 'next/image';
import Link from 'next/link';

import {
  ArrowRightIcon,
  FileText,
  Brain,
  Search,
  TestTube2,
  Shield,
  Zap,
  Database,
  GitBranch,
} from 'lucide-react';

import {
  CtaButton,
  FeatureCard,
  FeatureGrid,
  FeatureShowcase,
  FeatureShowcaseIconContainer,
  Hero,
  Pill,
  GradientSecondaryText,
} from '@kit/ui/marketing';
import { Trans } from '@kit/ui/trans';

import { withI18n } from '~/lib/i18n/with-i18n';

function Home() {
  return (
    <div className={'mt-4 flex flex-col space-y-24 py-14'}>
      <div className={'container mx-auto'}>
        <Hero
          pill={
            <Pill label={'AI-Powered'}>
              <span>Local-First Requirements Engineering Platform</span>
            </Pill>
          }
          title={
            <>
              <span>Transform Documents into</span>
              <GradientSecondaryText>
                Actionable Requirements
              </GradientSecondaryText>
            </>
          }
          subtitle={
            <span>
              Ingest specifications, extract requirements with AI, ask questions
              using RAG, and auto-generate test cases — all running locally with
              full data privacy.
            </span>
          }
          cta={<MainCallToActionButton />}
          image={
            <Image
              priority
              className={
                'dark:border-primary/10 rounded-2xl border border-gray-200'
              }
              width={3558}
              height={2222}
              src={`/images/dashboard.webp`}
              alt={`Requirements Engineering Dashboard`}
            />
          }
        />
      </div>

      {/* Core Capabilities Section */}
      <div className={'container mx-auto'}>
        <div
          className={'flex flex-col space-y-16 xl:space-y-32 2xl:space-y-36'}
        >
          <FeatureShowcase
            heading={
              <>
                <b className="font-semibold dark:text-white">
                  AI-Driven Requirements Engineering
                </b>
                .{' '}
                <span className="text-muted-foreground font-normal">
                  From document ingestion to test generation — streamline your
                  entire requirements workflow with intelligent automation.
                </span>
              </>
            }
            icon={
              <FeatureShowcaseIconContainer>
                <Brain className="h-5" />
                <span>Intelligent Automation</span>
              </FeatureShowcaseIconContainer>
            }
          >
            <FeatureGrid>
              <FeatureCard
                className={'relative col-span-2 overflow-hidden'}
                label={'Smart Document Ingestion'}
                description={`Upload PDF, DOCX, or text files. Our AI extracts requirements automatically, detecting IDs, classifying types (functional, safety, cybersecurity, etc.), and inferring priority levels.`}
              />

              <FeatureCard
                className={
                  'relative col-span-2 w-full overflow-hidden lg:col-span-1'
                }
                label={'RAG-Powered Q&A'}
                description={`Ask natural language questions about your requirements. Semantic search with FAISS retrieves relevant context, and the LLM generates accurate, cited answers.`}
              />

              <FeatureCard
                className={'relative col-span-2 overflow-hidden lg:col-span-1'}
                label={'Auto Test Generation'}
                description={`Generate test cases directly from requirements. Templates for HMI, cybersecurity, performance, diagnostics, and more — or let the LLM craft custom steps.`}
              />

              <FeatureCard
                className={'relative col-span-2 overflow-hidden'}
                label={'Traceability Matrix'}
                description={`Track coverage from requirements to tests. Export to Excel, CSV, or JSON for integration with your existing tools and compliance workflows.`}
              />
            </FeatureGrid>
          </FeatureShowcase>

          {/* Technical Features Section */}
          <FeatureShowcase
            heading={
              <>
                <b className="font-semibold dark:text-white">
                  Built for Automotive & Embedded Systems
                </b>
                .{' '}
                <span className="text-muted-foreground font-normal">
                  Designed for safety-critical domains with specialized
                  classification for functional safety, cybersecurity, OBD/UDS
                  diagnostics, and more.
                </span>
              </>
            }
            icon={
              <FeatureShowcaseIconContainer>
                <Shield className="h-5" />
                <span>Domain Expertise</span>
              </FeatureShowcaseIconContainer>
            }
          >
            <FeatureGrid>
              <FeatureCard
                className={
                  'relative col-span-2 w-full overflow-hidden lg:col-span-1'
                }
                label={'Local-First Architecture'}
                description={`All processing happens on your infrastructure. Ollama-powered LLMs and embeddings run in Docker — no data leaves your network.`}
              />

              <FeatureCard
                className={'relative col-span-2 overflow-hidden lg:col-span-1'}
                label={'MLflow Telemetry'}
                description={`Track every ingestion run with MLflow. Reproducible experiments, DVC-managed artifacts, and full audit trails for compliance.`}
              />

              <FeatureCard
                className={'relative col-span-2 overflow-hidden'}
                label={'Session-Scoped Isolation'}
                description={`Each project lives in its own session with isolated requirements, indexes, and conversation history. Parallel workflows without interference.`}
              />

              <FeatureCard
                className={
                  'relative col-span-2 w-full overflow-hidden lg:col-span-1'
                }
                label={'Flexible Classification'}
                description={`YAML-driven lexicons for requirement types. Easily extend for new domains — aerospace, medical devices, industrial automation.`}
              />

              <FeatureCard
                className={'relative col-span-2 overflow-hidden lg:col-span-1'}
                label={'API-First Design'}
                description={`RESTful FastAPI backend with endpoints for /ingest, /index, /qa, and /generate-tests. Integrate with CI/CD, PLM, or custom tooling.`}
              />
            </FeatureGrid>
          </FeatureShowcase>
        </div>
      </div>

      {/* How It Works Section */}
      <div className={'container mx-auto'}>
        <div className="text-center mb-12">
          <h2 className="text-3xl font-bold tracking-tight dark:text-white sm:text-4xl">
            How It Works
          </h2>
          <p className="text-muted-foreground mt-4 text-lg">
            From raw documents to tested requirements in four simple steps
          </p>
        </div>
        <div className="grid gap-8 md:grid-cols-2 lg:grid-cols-4">
          <WorkflowStep
            icon={<FileText className="h-8 w-8" />}
            step="1"
            title="Upload Documents"
            description="Drag and drop your specification files — PDF, DOCX, or plain text."
          />
          <WorkflowStep
            icon={<Brain className="h-8 w-8" />}
            step="2"
            title="Extract & Classify"
            description="AI identifies requirements, assigns types, and infers priorities automatically."
          />
          <WorkflowStep
            icon={<Search className="h-8 w-8" />}
            step="3"
            title="Query & Explore"
            description="Ask questions in natural language. Get answers with citations from your docs."
          />
          <WorkflowStep
            icon={<TestTube2 className="h-8 w-8" />}
            step="4"
            title="Generate Tests"
            description="Create test cases with traceability. Export to Excel for your QA team."
          />
        </div>
      </div>

      {/* Stats Section */}
      <div className={'container mx-auto'}>
        <div className="bg-muted/50 rounded-2xl p-8 md:p-12">
          <div className="grid gap-8 md:grid-cols-4 text-center">
            <StatItem value="13+" label="Requirement Types" />
            <StatItem value="100%" label="Local Processing" />
            <StatItem value="5+" label="Export Formats" />
            <StatItem value="∞" label="Scalable Sessions" />
          </div>
        </div>
      </div>
    </div>
  );
}

export default withI18n(Home);

function MainCallToActionButton() {
  return (
    <div className={'flex space-x-4'}>
      <CtaButton>
        <Link href={'/auth/sign-up'}>
          <span className={'flex items-center space-x-0.5'}>
            <span>Start Analyzing</span>

            <ArrowRightIcon
              className={
                'animate-in fade-in slide-in-from-left-8 h-4' +
                ' zoom-in fill-mode-both delay-1000 duration-1000'
              }
            />
          </span>
        </Link>
      </CtaButton>

      <CtaButton variant={'link'}>
        <Link href={'/home'}>
          <span>View Demo</span>
        </Link>
      </CtaButton>
    </div>
  );
}

function WorkflowStep({
  icon,
  step,
  title,
  description,
}: {
  icon: React.ReactNode;
  step: string;
  title: string;
  description: string;
}) {
  return (
    <div className="flex flex-col items-center text-center p-6 rounded-xl bg-background border">
      <div className="bg-primary/10 text-primary rounded-full p-4 mb-4">
        {icon}
      </div>
      <span className="text-sm font-medium text-muted-foreground mb-2">
        Step {step}
      </span>
      <h3 className="font-semibold text-lg mb-2 dark:text-white">{title}</h3>
      <p className="text-muted-foreground text-sm">{description}</p>
    </div>
  );
}

function StatItem({ value, label }: { value: string; label: string }) {
  return (
    <div>
      <div className="text-4xl font-bold text-primary">{value}</div>
      <div className="text-muted-foreground mt-1">{label}</div>
    </div>
  );
}
