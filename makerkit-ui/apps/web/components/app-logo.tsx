import Link from 'next/link';

import { cn } from '@kit/ui/utils';

function LogoImage({
  className,
  width = 120,
}: {
  className?: string;
  width?: number;
}) {
  return (
    <div
      className={cn(
        'flex items-center gap-2 font-bold text-xl',
        className
      )}
    >
      <svg
        width={32}
        height={32}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="text-primary"
      >
        {/* Document base */}
        <rect
          x="6"
          y="2"
          width="16"
          height="22"
          rx="2"
          className="fill-primary/20 stroke-primary"
          strokeWidth="2"
        />
        {/* Document lines */}
        <line x1="10" y1="8" x2="18" y2="8" className="stroke-primary" strokeWidth="2" strokeLinecap="round" />
        <line x1="10" y1="12" x2="18" y2="12" className="stroke-primary" strokeWidth="2" strokeLinecap="round" />
        <line x1="10" y1="16" x2="15" y2="16" className="stroke-primary" strokeWidth="2" strokeLinecap="round" />
        {/* AI Brain circle */}
        <circle
          cx="22"
          cy="22"
          r="8"
          className="fill-primary"
        />
        {/* AI brain pattern */}
        <path
          d="M19 22h6M22 19v6M20 20l4 4M24 20l-4 4"
          stroke="white"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      </svg>
      <span className="text-primary dark:text-white">
        Req<span className="text-primary">AI</span>
      </span>
    </div>
  );
}

export function AppLogo({
  href,
  label,
  className,
}: {
  href?: string | null;
  className?: string;
  label?: string;
}) {
  if (href === null) {
    return <LogoImage className={className} />;
  }

  return (
    <Link aria-label={label ?? 'Home Page'} href={href ?? '/'}>
      <LogoImage className={className} />
    </Link>
  );
}
