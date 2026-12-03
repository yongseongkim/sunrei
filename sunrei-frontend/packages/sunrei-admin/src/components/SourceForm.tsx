'use client';

import { getApiErrorMessage } from '@/lib/api-client';
import { sourceSchema, SourceFormValue } from '@/lib/schemas';
import { useCreateSource, useSource, useUpdateSource } from '@/lib/hooks/use-sources';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import ImageUpload from '@/components/ImageUpload';
import ResponsiveImage from '@/components/ResponsiveImage';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertCircle, Loader2 } from 'lucide-react';
import { useEffect } from 'react';
import { useForm } from 'react-hook-form';
import { useReturnToList } from '@/lib/hooks/use-list-navigation';
import { CreateSourceRequest, UpdateSourceRequest } from '@/api/admin';
import { isLinkOutSource, SOURCE_TYPES } from '@/lib/source-types';

type SourceFormProps =
  | { mode: 'create' }
  | { mode: 'edit'; sourceId: string };

export default function SourceForm(props: SourceFormProps) {
  const mode = props.mode;
  const sourceId = props.mode === 'edit' ? props.sourceId : undefined;
  const returnToList = useReturnToList('/sources');
  const { data: source, isLoading } = useSource(sourceId || '');
  const createMutation = useCreateSource();
  const updateMutation = useUpdateSource();

  const {
    register,
    handleSubmit,
    watch,
    setValue,
    reset,
    formState: { errors },
  } = useForm<SourceFormValue>({
    resolver: zodResolver(sourceSchema),
    defaultValues: {
      type: 'YOUTUBE',
      name: '',
      nameEn: '',
      nameKo: '',
      synopsis: '',
      externalUrl: '',
      posterImage: null,
    },
  });

  useEffect(() => {
    if (source) {
      reset({
        type: source.type,
        name: source.name,
        nameEn: source.nameEn ?? '',
        nameKo: source.nameKo ?? '',
        synopsis: source.synopsis ?? '',
        externalUrl: source.externalUrl ?? '',
        posterImage: source.posterImage ?? null,
      });
    }
  }, [source, reset]);

  const type = watch('type');
  const linksOut = isLinkOutSource(type);

  const onSubmit = (data: SourceFormValue) => {
    const isLinkOut = isLinkOutSource(data.type);
    const payload: CreateSourceRequest = {
      type: data.type,
      name: data.name.trim(),
      nameEn: isLinkOut ? null : data.nameEn?.trim() || null,
      nameKo: isLinkOut ? null : data.nameKo?.trim() || null,
      synopsis: isLinkOut ? null : data.synopsis?.trim() || null,
      externalUrl: data.externalUrl?.trim() || null,
      posterImage: isLinkOut ? (source?.posterImage ?? null) : (data.posterImage ?? null),
    };

    if (mode === 'edit' && sourceId) {
      updateMutation.mutate(
        { id: sourceId, data: payload as UpdateSourceRequest },
        { onSuccess: returnToList }
      );
    } else {
      createMutation.mutate(payload, {
        onSuccess: returnToList,
      });
    }
  };

  const error =
    getApiErrorMessage(createMutation.error) ||
    getApiErrorMessage(updateMutation.error) ||
    null;

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-[400px]">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          {mode === 'create' ? 'New Source' : 'Edit Source'}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {linksOut
            ? 'Link-out source (YouTube/Instagram) — provides the channel/profile link.'
            : 'Managed work (TV/Anime/Other) — renders a Sunrei info page.'}
        </p>
      </div>

      <Card>
        <CardContent className="pt-6">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {error && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label>Type *</Label>
                <div className="flex gap-2 flex-wrap">
                  {SOURCE_TYPES.map((t) => (
                    <Button
                      key={t}
                      type="button"
                      variant={type === t ? 'default' : 'outline'}
                      size="sm"
                      onClick={() => setValue('type', t)}
                    >
                      {t}
                    </Button>
                  ))}
                </div>
              </div>
              <div className="space-y-2">
                <Label htmlFor="name">Name *</Label>
                <Input id="name" {...register('name')} placeholder="Source name" />
                {errors.name && (
                  <p className="text-sm text-destructive">{errors.name.message as string}</p>
                )}
              </div>
            </div>

            {!linksOut && (
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="nameEn">Name (English)</Label>
                  <Input id="nameEn" {...register('nameEn')} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="nameKo">Name (한국어)</Label>
                  <Input id="nameKo" {...register('nameKo')} />
                </div>
                <div className="space-y-2 md:col-span-2">
                  <Label htmlFor="synopsis">Synopsis</Label>
                  <Textarea id="synopsis" {...register('synopsis')} rows={3} />
                </div>
              </div>
            )}

            {/* Instagram 아바타는 프로필 사진을 저장해 둔 사본이라 수집 스크립트만 바꾼다. 서버는 Instagram을 호출하지 않는다. */}
            {type === 'INSTAGRAM' && (
              <div className="space-y-2">
                <Label>Avatar</Label>
                <div className="flex items-center gap-2.5">
                  <div className="h-11 w-11 shrink-0 overflow-hidden rounded-full border bg-muted">
                    {watch('posterImage') && (
                      <ResponsiveImage
                        multiSizeImage={watch('posterImage')!}
                        alt="Profile picture"
                        size="small"
                        className="h-full w-full object-cover"
                      />
                    )}
                  </div>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    Updated by the collection script only:
                    <br />
                    <code className="font-mono text-[11.5px] text-foreground">
                      instagram_accounts.py update --refresh-picture
                    </code>
                  </p>
                </div>
              </div>
            )}
            {!linksOut && (
              <div className="space-y-2">
                <Label>Poster image</Label>
                <ImageUpload
                  images={watch('posterImage') ? [watch('posterImage')!] : []}
                  onChange={(imgs) => setValue('posterImage', imgs[0] ?? null)}
                  label="Poster"
                  maxImages={1}
                />
              </div>
            )}

            <div className="space-y-2">
              <Label htmlFor="externalUrl">
                {linksOut ? 'Channel / profile URL *' : 'Where to watch'}
              </Label>
              <Input
                id="externalUrl"
                {...register('externalUrl')}
                type="url"
                placeholder="https://..."
              />
              {errors.externalUrl && (
                <p className="text-sm text-destructive">
                  {errors.externalUrl.message as string}
                </p>
              )}
            </div>

            <div className="flex gap-2 justify-end">
              <Button type="button" variant="outline" onClick={returnToList}>
                Cancel
              </Button>
              <Button type="submit" disabled={createMutation.isPending || updateMutation.isPending}>
                {mode === 'create' ? 'Create' : 'Save'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
