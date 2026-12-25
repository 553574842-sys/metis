export function MetisMark({ height = 22, className }: { height?: number; className?: string }) {
  const width = Math.round(height * 288 / 174)
  return <svg className={`metis-mark${className ? ` ${className}` : ''}`} xmlns="http://www.w3.org/2000/svg" viewBox="0 0 288 174" width={width} height={height} fill="currentColor" aria-hidden="true" focusable="false">
    <path d="M38 1 0 174h59.1l12.3-58.5L125.5 174h72L38 1Z" />
    <path d="M137.7 11 125.7 63l100 111h62L137.7 11Z" />
  </svg>
}

export function MetisLogo({ stacked = false, markHeight = 22, className }: { stacked?: boolean; markHeight?: number; className?: string }) {
  return <span className={`metis-logo${stacked ? ' stacked' : ''}${className ? ` ${className}` : ''}`} role="img" aria-label="Metis">
    <MetisMark height={markHeight} />
    <span className="metis-logo-word" aria-hidden="true">METIS</span>
  </span>
}