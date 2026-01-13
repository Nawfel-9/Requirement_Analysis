'use client';

import { useState } from 'react';
import { Pencil, RotateCw, Check, X, Trash2, ChevronDown, ChevronUp, FileText } from 'lucide-react';
import { Button } from '../ui/button';
import { Badge } from '../ui/badge';

type TestCase = {
  id: string;
  test_id: string;
  req_id: string;
  title: string;
  priority: 'must' | 'should' | 'may' | 'unspecified';
  steps: string[];
  expected: string;
  status: 'pending' | 'approved' | 'rejected';
  is_manual: boolean;
  is_edited: boolean;
  version: number;
};

type TestCaseCardProps = {
  testCase: TestCase;
  onEdit: (testCase: TestCase) => void;
  onRegenerate: (id: string) => void;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  onDelete: (id: string) => void;
  isRegenerating?: boolean;
};

const statusConfig = {
  pending: {
    color: 'warning',
    borderColor: 'border-l-yellow-400',
    icon: '⏱️',
    label: 'Pending Review'
  },
  approved: {
    color: 'success',
    borderColor: 'border-l-green-500',
    icon: '✓',
    label: 'Approved'
  },
  rejected: {
    color: 'error',
    borderColor: 'border-l-red-500',
    icon: '✗',
    label: 'Rejected'
  },
} as const;

const priorityConfig = {
  must: { variant: 'error' as const, icon: '🔴', label: 'Must Have' },
  should: { variant: 'warning' as const, icon: '🟡', label: 'Should Have' },
  may: { variant: 'info' as const, icon: '🔵', label: 'May Have' },
  unspecified: { variant: 'default' as const, icon: '⚪', label: 'Unspecified' },
};

export function TestCaseCard({
  testCase,
  onEdit,
  onRegenerate,
  onApprove,
  onReject,
  onDelete,
  isRegenerating = false,
}: TestCaseCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [isHovered, setIsHovered] = useState(false);

  const statusInfo = statusConfig[testCase.status];
  const priorityInfo = priorityConfig[testCase.priority];

  return (
    <div
      className={`
        group relative bg-gray-800 rounded-xl border-l-4 ${statusInfo.borderColor}
        shadow-sm hover:shadow-md transition-all duration-200
        border border-gray-700 overflow-hidden
      `}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      {/* Header Section */}
      <div className="p-5">
        <div className="flex items-start justify-between mb-3">
          {/* Test ID and Requirement Link */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-2">
              <FileText className="h-4 w-4 text-primary-400 flex-shrink-0" />
              <span className="font-mono text-sm font-semibold text-white">
                {testCase.test_id}
              </span>
              <span className="text-gray-500">→</span>
              <span className="font-mono text-xs text-gray-300 bg-gray-700 px-2 py-0.5 rounded">
                {testCase.req_id}
              </span>
            </div>

            {/* Title */}
            <h3 className="text-base font-semibold text-white leading-snug">
              {testCase.title}
            </h3>
          </div>

          {/* Status Badge */}
          <div className="flex-shrink-0 ml-4">
            <Badge variant={statusInfo.color} size="md">
              <span className="mr-1">{statusInfo.icon}</span>
              {statusInfo.label}
            </Badge>
          </div>
        </div>

        {/* Meta Info Row */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Priority Badge */}
          <Badge variant={priorityInfo.variant} size="sm">
            <span className="mr-1">{priorityInfo.icon}</span>
            {priorityInfo.label}
          </Badge>

          {/* Manual Badge */}
          {testCase.is_manual && (
            <Badge variant="purple" size="sm">
              ✏️ Manual
            </Badge>
          )}

          {/* Edited Badge */}
          {testCase.is_edited && (
            <Badge variant="info" size="sm">
              📝 Edited
            </Badge>
          )}

          {/* Version Badge */}
          {testCase.version > 1 && (
            <Badge variant="default" size="sm">
              v{testCase.version}
            </Badge>
          )}
        </div>

        {/* Expand/Collapse Toggle */}
        <button
          onClick={() => setExpanded(!expanded)}
          className="mt-4 flex items-center gap-2 text-sm text-primary-400 hover:text-primary-300 font-medium transition-colors"
        >
          {expanded ? (
            <>
              <ChevronUp size={16} />
              Hide Details
            </>
          ) : (
            <>
              <ChevronDown size={16} />
              Show Details
            </>
          )}
        </button>

        {/* Expandable Content */}
        {expanded && (
          <div className="mt-4 space-y-4 pt-4 border-t border-gray-700 animate-fadeIn">
            {/* Steps */}
            <div>
              <h4 className="text-sm font-semibold text-gray-300 mb-2">
                Test Steps:
              </h4>
              <ol className="list-decimal list-inside space-y-2">
                {testCase.steps.map((step, idx) => (
                  <li key={idx} className="text-sm text-gray-300 leading-relaxed pl-2">
                    {step}
                  </li>
                ))}
              </ol>
            </div>

            {/* Expected Outcome */}
            <div>
              <h4 className="text-sm font-semibold text-gray-300 mb-2">
                Expected Outcome:
              </h4>
              <p className="text-sm text-gray-300 leading-relaxed bg-gray-700 p-3 rounded-lg">
                {testCase.expected}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Actions Footer - Visible on hover or always on mobile */}
      <div
        className={`
          px-5 py-3 bg-gray-900 border-t border-gray-700
          transition-all duration-200
          ${isHovered ? 'opacity-100' : 'opacity-0 md:opacity-100'}
        `}
      >
        <div className="flex gap-2 flex-wrap">
          <Button
            variant="outline"
            size="sm"
            onClick={() => onEdit(testCase)}
            icon={<Pencil size={14} />}
          >
            Edit
          </Button>

          {!testCase.is_manual && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => onRegenerate(testCase.id)}
              disabled={isRegenerating}
              loading={isRegenerating}
              icon={!isRegenerating && <RotateCw size={14} />}
            >
              {isRegenerating ? 'Regenerating...' : 'Regenerate'}
            </Button>
          )}

          {testCase.status !== 'approved' && (
            <Button
              variant="primary"
              size="sm"
              onClick={() => onApprove(testCase.id)}
              icon={<Check size={14} />}
            >
              Approve
            </Button>
          )}

          {testCase.status !== 'rejected' && (
            <Button
              variant="danger"
              size="sm"
              onClick={() => onReject(testCase.id)}
              icon={<X size={14} />}
            >
              Reject
            </Button>
          )}

          <Button
            variant="ghost"
            size="sm"
            onClick={() => onDelete(testCase.id)}
            icon={<Trash2 size={14} />}
            className="ml-auto text-red-600 hover:text-red-700 hover:bg-red-50"
          >
            Delete
          </Button>
        </div>
      </div>
    </div>
  );
}
