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
      answer: `ReqAI is an assistant for requirements engineering. It extracts requirements from documents, classifies them, answers questions about them with citations, and generates test cases linked to each requirement.`,
    },
    {
      question: `Does my data leave my network?`,
      answer: `Yes. The text of your documents is sent to Mistral AI to compute embeddings and answers, and is stored in your Supabase database. Do not upload confidential documents without permission.`,
    },
    {
      question: `What types of requirements can ReqAI classify?`,
      answer: `ReqAI supports 13 requirement types: functional, functional safety, cybersecurity, timing/real-time, diagnostics (OBD/UDS), interface/HMI, ECU networking, performance, reliability, environmental/EMC, compliance, testing/validation, and security/privacy.`,
    },
    {
      question: `What document formats are supported?`,
      answer: `Currently, ReqAI supports PDF, DOCX, and plain text files. The ingestion engine extracts paragraphs, detects requirement IDs, and classifies each requirement automatically.`,
    },
    {
      question: `How does the Q&A feature work?`,
      answer: `ReqAI searches your requirements by meaning with pgvector, asks a Mistral model to rank the results, then writes an answer that cites the requirement IDs. Check the citations: a language model can be wrong.`,
    },
    {
      question: `Can I generate test cases automatically?`,
      answer: `Yes! ReqAI can generate test cases from your requirements. It uses domain-specific templates for HMI, cybersecurity, performance, diagnostics, and more — or you can enable LLM mode for custom step generation.`,
    },
    {
      question: `How do I deploy ReqAI?`,
      answer: `You need a Supabase project and a Mistral API key. Docker Compose starts the API, and pnpm starts the website. The README explains each step.`,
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
