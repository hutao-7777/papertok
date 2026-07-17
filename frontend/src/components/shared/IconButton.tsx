interface IconButtonProps {
  icon: string;
  label: string;
  onClick?: () => void;
  href?: string;
  active?: boolean;
}

export function IconButton({ icon, label, onClick, href, active }: IconButtonProps) {
  const classes = `inline-flex items-center gap-1.5 px-2 py-1 text-[13px] font-body rounded
    ${active ? "text-accent bg-accent/5" : "text-text-secondary hover:text-accent hover:bg-accent/5"}
    transition-colors cursor-pointer`;

  if (href) {
    return <a href={href} target="_blank" rel="noopener noreferrer" className={classes}>{icon} <span>{label}</span></a>;
  }
  return <button onClick={onClick} className={classes}>{icon} <span>{label}</span></button>;
}
