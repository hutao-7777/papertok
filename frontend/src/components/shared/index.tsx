// Button
interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md" | "lg";
}

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  children,
  ...props
}: ButtonProps) {
  const base = "inline-flex items-center justify-center font-body tracking-wider transition-all duration-200 active:scale-[0.98]";
  const variants = {
    primary: "bg-accent text-white hover:bg-accent/90",
    secondary: "bg-input text-text-primary hover:bg-border",
    ghost: "text-text-secondary hover:text-accent",
  };
  const sizes = {
    sm: "px-3 py-1 text-[12px]",
    md: "px-6 py-2 text-[14px]",
    lg: "px-8 py-3 text-[16px]",
  };

  return (
    <button
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

// Spinner
export function Spinner({ className = "" }: { className?: string }) {
  return (
    <div className={`inline-block animate-spin rounded-full border-2 border-border border-t-accent h-5 w-5 ${className}`}
      role="status" aria-label="加载中" />
  );
}
