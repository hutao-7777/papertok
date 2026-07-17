import type React from "react";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md" | "lg";
  children: React.ReactNode;
}

export function Button({ variant = "primary", size = "md", children, className = "", ...props }: ButtonProps) {
  const base = "inline-flex items-center justify-center font-body tracking-wider transition-all duration-200 active:scale-[0.98]";
  const variants = {
    primary: "bg-accent text-white hover:bg-accent/90",
    secondary: "border border-border text-text-secondary hover:bg-card hover:text-text-primary",
    ghost: "text-text-secondary hover:text-accent",
  };
  const sizes = {
    sm: "px-3 py-1.5 text-[12px]",
    md: "px-5 py-2 text-[13px]",
    lg: "px-6 py-2.5 text-[14px]",
  };
  return (
    <button className={`${base} ${variants[variant]} ${sizes[size]} ${className}`} {...props}>
      {children}
    </button>
  );
}
