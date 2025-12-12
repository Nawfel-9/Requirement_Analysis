import Link from 'next/link';

import { ArrowRight, ChevronDown } from 'lucide-react';

import { Button } from '@kit/ui/button';
import { Trans } from '@kit/ui/trans';

import { SitePageHeader } from '~/(marketing)/_components/site-page-header';
import { createI18nServerInstance } from '~/lib/i18n/i18n.server';
import { withI18n } from '~/lib/i18n/with-i18n';

export const generateMetadata = async () => {
  const { t } = await createI18nServerInstance();

  return {
    title: t('marketing:faq'),
  };
};

async function FAQPage() {
  const { t } = await createI18nServerInstance();

  // FAQ items for ReqAI - Requirements Engineering Platform
  const faqItems = [
    {
      question: `What is ReqAI?`,
      answer: `ReqAI is a local-first AI platform for requirements engineering. It helps you extract requirements from documents (PDF, DOCX), classify them automatically, ask questions using RAG (Retrieval-Augmented Generation), and generate test cases with full traceability.`,
    },
    {
      question: `Does my data leave my network?`,
      answer: `No. ReqAI is designed with a local-first architecture. All AI processing happens on your infrastructure using Ollama-powered LLMs. Your sensitive specification documents never leave your network.`,
    },
    {
      question: `What types of requirements can ReqAI classify?`,
      answer: `ReqAI supports 13+ requirement types out of the box: functional, functional safety, cybersecurity, timing/real-time, diagnostics (OBD/UDS), interface/HMI, ECU networking, performance, reliability, environmental/EMC, compliance, testing/validation, and security/privacy.`,
    },
    {
      question: `What document formats are supported?`,
      answer: `Currently, ReqAI supports PDF, DOCX, and plain text files. The ingestion engine extracts paragraphs, detects requirement IDs, and classifies each requirement automatically.`,
    },
    {
      question: `How does the Q&A feature work?`,
      answer: `ReqAI uses FAISS for semantic search and your chosen Ollama model for answer generation. When you ask a question, it finds the most relevant requirements, then generates an accurate answer with citations.`,
    },
    {
      question: `Can I generate test cases automatically?`,
      answer: `Yes! ReqAI can generate test cases from your requirements. It uses domain-specific templates for HMI, cybersecurity, performance, diagnostics, and more — or you can enable LLM mode for custom step generation.`,
    },
    {
      question: `How do I deploy ReqAI?`,
      answer: `ReqAI uses Docker Compose for easy deployment. A single command boots the API, Ollama, and optional MLflow server. Check the README for detailed setup instructions.`,
    },
    {
      question: `Is there experiment tracking?`,
      answer: `Yes. ReqAI integrates with MLflow for telemetry. Every ingestion run is logged with DVC hashes for full reproducibility and audit trails.`,
    },
  ];

  const structuredData = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: faqItems.map((item) => {
      return {
        '@type': 'Question',
        name: item.question,
        acceptedAnswer: {
          '@type': 'Answer',
          text: item.answer,
        },
      };
    }),
  };

  return (
    <>
      <script
        key={'ld:json'}
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(structuredData) }}
      />

      <div className={'flex flex-col space-y-4 xl:space-y-8'}>
        <SitePageHeader
          title={t('marketing:faq')}
          subtitle={t('marketing:faqSubtitle')}
        />

        <div className={'container flex flex-col space-y-8 pb-16'}>
          <div className="flex w-full max-w-xl flex-col">
            {faqItems.map((item, index) => {
              return <FaqItem key={index} item={item} />;
            })}
          </div>

          <div>
            <Button asChild variant={'outline'}>
              <Link href={'/contact'}>
                <span>
                  <Trans i18nKey={'marketing:contactFaq'} />
                </span>

                <ArrowRight className={'ml-2 w-4'} />
              </Link>
            </Button>
          </div>
        </div>
      </div>
    </>
  );
}

export default withI18n(FAQPage);

function FaqItem({
  item,
}: React.PropsWithChildren<{
  item: {
    question: string;
    answer: string;
  };
}>) {
  return (
    <details className={'group border-b px-2 py-4 last:border-b-transparent'}>
      <summary
        className={
          'flex items-center justify-between hover:cursor-pointer hover:underline'
        }
      >
        <h2
          className={
            'hover:underline-none cursor-pointer font-sans font-medium'
          }
        >
          <Trans i18nKey={item.question} defaults={item.question} />
        </h2>

        <div>
          <ChevronDown
            className={'h-5 transition duration-300 group-open:-rotate-180'}
          />
        </div>
      </summary>

      <div className={'text-muted-foreground flex flex-col space-y-2 py-1'}>
        <Trans i18nKey={item.answer} defaults={item.answer} />
      </div>
    </details>
  );
}
