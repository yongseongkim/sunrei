import { SourceType } from '@/api/admin';

export interface SourceTypeMeta {
  label: string;
  linksOut: boolean;
  behaviorLabel: string;
}

export const SOURCE_TYPE_META: Record<SourceType, SourceTypeMeta> = {
  YOUTUBE: { label: 'YouTube', linksOut: true, behaviorLabel: 'Links out ↗' },
  INSTAGRAM: { label: 'Instagram', linksOut: true, behaviorLabel: 'Links out ↗' },
  TV: { label: 'TV', linksOut: false, behaviorLabel: 'Managed page' },
  ANIME: { label: 'Anime', linksOut: false, behaviorLabel: 'Managed page' },
  OTHER: { label: 'Other', linksOut: false, behaviorLabel: 'Managed page' },
};

export const SOURCE_TYPES: readonly SourceType[] = [
  SourceType.Youtube,
  SourceType.Instagram,
  SourceType.Tv,
  SourceType.Anime,
  SourceType.Other,
];

export function isLinkOutSource(type: SourceType): boolean {
  return SOURCE_TYPE_META[type].linksOut;
}

export function sourceTypeLabel(type: SourceType): string {
  return SOURCE_TYPE_META[type].label;
}

export function sourceTypeBehavior(type: SourceType): string {
  return SOURCE_TYPE_META[type].behaviorLabel;
}
