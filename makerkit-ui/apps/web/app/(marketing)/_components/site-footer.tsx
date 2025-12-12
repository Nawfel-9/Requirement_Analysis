import { Footer } from '@kit/ui/marketing';
import { Trans } from '@kit/ui/trans';

import { AppLogo } from '~/components/app-logo';
import appConfig from '~/config/app.config';

export function SiteFooter() {
  return (
    <Footer
      logo={<AppLogo className="w-[85px] md:w-[95px]" />}
      description={
        <span>
          AI-powered requirements engineering. Extract, classify, query, and
          generate test cases from your specifications.
        </span>
      }
      copyright={
        <Trans
          i18nKey="marketing:copyright"
          values={{
            product: appConfig.name,
            year: new Date().getFullYear(),
          }}
        />
      }
      sections={[
        {
          heading: 'Get Started',
          links: [
            {
              href: '/auth/sign-in',
              label: <Trans i18nKey="auth:signIn" />,
            },
            {
              href: '/auth/sign-up',
              label: <Trans i18nKey="auth:signUp" />,
            },
          ],
        },
        {
          heading: 'Resources',
          links: [
            {
              href: '/faq',
              label: 'FAQ',
            },
            {
              href: 'https://github.com/Nawfel-9/Requirement_Analysis',
              label: 'GitHub',
            },
          ],
        },
        {
          heading: <Trans i18nKey="marketing:legal" />,
          links: [
            {
              href: '/terms-of-service',
              label: <Trans i18nKey="marketing:termsOfService" />,
            },
            {
              href: '/privacy-policy',
              label: <Trans i18nKey="marketing:privacyPolicy" />,
            },
            {
              href: '/cookie-policy',
              label: <Trans i18nKey="marketing:cookiePolicy" />,
            },
          ],
        },
      ]}
    />
  );
}
