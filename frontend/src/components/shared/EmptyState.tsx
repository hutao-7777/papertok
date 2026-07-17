interface EmptyStateProps {
  icon?: string;
  message: string;
  action?: { label: string; onClick: () => void };
}

export function EmptyState({ icon = "📄", message, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center py-20 px-4 text-center">
      <span className="text-4xl mb-4 opacity-40">{icon}</span>
      <p className="text-text-secondary font-body text-[14px] max-w-md">{message}</p>
      {action && (
        <button onClick={action.onClick}
          className="mt-4 px-4 py-2 bg-accent text-white rounded font-body text-[13px] hover:bg-accent/90 transition-colors">
          {action.label}
        </button>
      )}
    </div>
  );
}
