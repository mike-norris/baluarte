export const COMPANY = "Open Range Labs, LLC";

/** The Baluarte logo without the wordmark. Served from public/ because the CSP blocks data: images. */
export function BrandMark({ size = 24, className }: { size?: number; className?: string }) {
  return <img src="/baluarte-mark.svg" width={size} height={size} alt="" className={className} />;
}
