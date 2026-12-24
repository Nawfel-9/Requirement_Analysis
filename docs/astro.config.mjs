import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  site: 'https://nawfel-9.github.io',
  base: '/Requirement_Analysis',
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: "ReqAI",
      description: "Requirements, answers with citations and test cases from technical documents.",
      logo: { src: './src/assets/mark.svg', alt: '' },
      locales: {
        root: { label: 'English', lang: 'en' },
        fr: { label: 'Français', lang: 'fr' },
      },
      favicon: '/favicon.svg',
      social: [{ icon: 'github', label: 'Source code', href: 'https://github.com/Nawfel-9/Requirement_Analysis' }],
      customCss: [
        '@fontsource-variable/stix-two-text/wght.css',
        '@fontsource-variable/stix-two-text/wght-italic.css',
        '@fontsource-variable/ibm-plex-sans/wght.css',
        '@fontsource/ibm-plex-mono/400.css',
        'katex/dist/katex.min.css',
        './src/styles/report.css',
      ],
      sidebar: [
        {
          label: "Report", translations: { fr: "Rapport" },
          items: [
            { label: "Summary", translations: { fr: "RÃ©sumÃ©" }, slug: "index" },
            { label: "1  From document to requirements", translations: { fr: "1  Du document aux exigences" }, slug: "report/extraction" },
            { label: "2  Questions and answers", translations: { fr: "2  Questions et rÃ©ponses" }, slug: "report/search" },
            { label: "3  Test cases", translations: { fr: "3  Cas de test" }, slug: "report/tests" },
            { label: "4  Discussion", translations: { fr: "4  Discussion" }, slug: "report/discussion" },
          ],
        },
        {
          label: "Using the project", translations: { fr: "Utiliser le projet" },
          items: [
            { label: "Install and run", translations: { fr: "Installer et lancer" }, slug: "guide/install" },
            { label: "Code and API", translations: { fr: "Code et API" }, slug: "guide/code" },
          ],
        },
      ],
    }),
  ],
});
