import React from "react";
import { clsx } from "clsx";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  className?: string;
  render: (row: T) => React.ReactNode;
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[];
  data: T[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  emptyMessage?: string;
  className?: string;
}

export function DataTable<T>({
  columns,
  data,
  rowKey,
  onRowClick,
  emptyMessage = "No records found.",
  className,
}: DataTableProps<T>) {
  if (data.length === 0) {
    return (
      <div
        className={clsx(
          "rounded-lg border border-border bg-surface px-4 py-8 text-center font-mono text-xs text-muted",
          className
        )}
      >
        {emptyMessage}
      </div>
    );
  }

  return (
    <div
      className={clsx(
        "overflow-x-auto rounded-lg border border-border bg-surface",
        className
      )}
    >
      <table className="w-full border-collapse text-left text-xs">
        <thead>
          <tr className="border-b border-border bg-background/60">
            {columns.map((col) => (
              <th
                key={col.key}
                className={clsx(
                  "px-4 py-2.5 font-mono text-[11px] font-medium uppercase tracking-wider text-muted",
                  col.align === "right" && "text-right",
                  col.className
                )}
              >
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {data.map((row) => (
            <tr
              key={rowKey(row)}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={clsx(
                "transition-colors",
                onRowClick
                  ? "cursor-pointer hover:bg-zinc-900/70"
                  : "hover:bg-zinc-900/40"
              )}
            >
              {columns.map((col) => (
                <td
                  key={col.key}
                  className={clsx(
                    "px-4 py-3 text-foreground",
                    col.align === "right" && "text-right",
                    col.className
                  )}
                >
                  {col.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
