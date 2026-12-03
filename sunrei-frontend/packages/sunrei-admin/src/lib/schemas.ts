import { PlaceCategory, SourceType } from '@/api/admin';
import { isLinkOutSource } from '@/lib/source-types';
import { z } from 'zod';

export const MAX_SUNREI_IMAGES = 10;
export const MAX_SPOT_IMAGES = 5;

// 생성된 MultiSizeImageDTO와 같은 모양을 유지한다.
export const imageSchema = z.object({
  images: z
    .array(
      z.object({
        url: z.string(),
        width: z.number().optional(),
        height: z.number().optional(),
      }),
    )
    .min(1),
});
export type ImageFormValue = z.infer<typeof imageSchema>;

// 생성된 PlaceInput과 PlaceDTO에서 address와 googleMapsId는 없거나 null일 수 있어서 nullish로 둔다.
export const placeInputSchema = z.object({
  id: z.string().optional(),
  category: z.nativeEnum(PlaceCategory).optional(),
  name: z.string().min(1),
  address: z.string().nullish(),
  latitude: z.number().finite().min(-90).max(90),
  longitude: z.number().finite().min(-180).max(180),
  googleMapsId: z.string().nullish(),
});
export type PlaceInputFormValue = z.infer<typeof placeInputSchema>;

export const spotSchema = z.object({
  id: z.string().optional(),
  title: z.string().min(1, 'Spot title is required'),
  context: z.string().optional(),
  sourceLink: z.string().url('Enter a full URL (https://…)').or(z.literal('')).optional(),
  // 서버는 장소 없는 새 spot을 거부하므로 저장 전에 막는다.
  place: placeInputSchema.nullable().refine((place): boolean => place !== null, 'Pick a place before saving'),
  tagIds: z.array(z.string()),
  images: z.array(imageSchema).max(MAX_SPOT_IMAGES),
});
export type SpotFormValue = z.infer<typeof spotSchema>;

export const sunreiSchema = z.object({
  sourceId: z.string().min(1, 'Source is required'),
  published: z.boolean(),
  title: z.string().min(1, 'Title is required'),
  summary: z.string().optional(),
  description: z.string().optional(),
  link: z.string().url('Enter a full URL (https://…)').or(z.literal('')).optional(),
  images: z.array(imageSchema).max(MAX_SUNREI_IMAGES),
  spots: z.array(spotSchema),
});
export type SunreiFormValue = z.infer<typeof sunreiSchema>;

export const sourceSchema = z
  .object({
    type: z.nativeEnum(SourceType),
    name: z.string().trim().min(1, 'Name is required'),
    nameEn: z.string().optional(),
    nameKo: z.string().optional(),
    synopsis: z.string().optional(),
    externalUrl: z.string().trim().optional(),
    posterImage: imageSchema.nullable(),
  })
  .superRefine((v, ctx) => {
    const isLinkOut = isLinkOutSource(v.type);
    const url = v.externalUrl?.trim() ?? '';
    if (isLinkOut && !url) {
      ctx.addIssue({
        path: ['externalUrl'],
        code: z.ZodIssueCode.custom,
        message: 'YouTube and Instagram sources require an external URL',
      });
      return;
    }
    if (url) {
      try {
        const parsed = new URL(url);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
          throw new Error('bad protocol');
        }
      } catch {
        ctx.addIssue({
          path: ['externalUrl'],
          code: z.ZodIssueCode.custom,
          message: 'Enter a valid http(s) URL',
        });
      }
    }
  });
export type SourceFormValue = z.infer<typeof sourceSchema>;
