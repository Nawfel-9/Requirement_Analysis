// makerkit-ui/apps/web/components/ui/card.tsx
/**
 * Reusable Card Component
 * Container with elevation and interactive variants
 */

import React from 'react';

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
    interactive?: boolean;
    elevated?: boolean;
    children: React.ReactNode;
    className?: string;
}

export const Card: React.FC<CardProps> = ({
    interactive = false,
    elevated = false,
    children,
    className = '',
    ...props
}) => {
    return (
        <div
            className={`
        bg-white rounded-lg border border-gray-200
        ${elevated ? 'shadow-md' : 'shadow-sm'}
        ${interactive ? 'hover-lift cursor-pointer hover:border-primary-300 transition-all duration-200' : ''}
        ${className}
      `}
            {...props}
        >
            {children}
        </div>
    );
};

export const CardHeader: React.FC<{ children: React.ReactNode; className?: string }> = ({
    children,
    className = ''
}) => {
    return (
        <div className={`px-6 py-4 border-b border-gray-200 ${className}`}>
            {children}
        </div>
    );
};

export const CardBody: React.FC<{ children: React.ReactNode; className?: string }> = ({
    children,
    className = ''
}) => {
    return (
        <div className={`px-6 py-4 ${className}`}>
            {children}
        </div>
    );
};

export const CardFooter: React.FC<{ children: React.ReactNode; className?: string }> = ({
    children,
    className = ''
}) => {
    return (
        <div className={`px-6 py-4 border-t border-gray-200 bg-gray-50 rounded-b-lg ${className}`}>
            {children}
        </div>
    );
};
