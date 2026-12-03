'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { AdminForbiddenError, auth } from '@/lib/auth';
import { getApiErrorMessage } from '@/lib/api-client';
import { config } from '@/lib/config';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Loader2, AlertCircle } from 'lucide-react';

interface GoogleTokenResponse {
  access_token?: string;
  error?: string;
}

interface GoogleIdentityNamespace {
  accounts?: {
    oauth2?: {
      initTokenClient: (options: {
        client_id: string;
        scope: string;
        callback: (response: GoogleTokenResponse) => void;
        error_callback: () => void;
      }) => { requestAccessToken: () => void };
    };
  };
}

function getGoogleIdentity(): GoogleIdentityNamespace | undefined {
  return (window as unknown as { google?: GoogleIdentityNamespace }).google;
}

export default function LoginPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGoogleSignIn = async () => {
    try {
      setLoading(true);
      setError(null);

      // Google Maps도 window.google을 쓰므로 GIS 네임스페이스가 있는지로 로드 여부를 확인한다.
      if (!getGoogleIdentity()?.accounts?.oauth2) {
        await new Promise<void>((resolve, reject) => {
          const script = document.createElement('script');
          script.src = 'https://accounts.google.com/gsi/client';
          script.onload = () => resolve();
          script.onerror = reject;
          document.head.appendChild(script);
        });
      }

      const oauth2 = getGoogleIdentity()?.accounts?.oauth2;
      if (!oauth2) {
        setError('Google Identity Services failed to load');
        setLoading(false);
        return;
      }

      const tokenClient = oauth2.initTokenClient({
        client_id: config.auth.googleClientId,
        scope: 'openid email profile',
        callback: async (response: GoogleTokenResponse) => {
          if (response.access_token) {
            try {
              await auth.loginWithGoogle(response.access_token);
              router.push('/');
            } catch (loginError) {
              if (!(loginError instanceof AdminForbiddenError)) {
                setError(getApiErrorMessage(loginError) || 'Failed to sign in');
              }
              setLoading(false);
            }
          } else if (response.error) {
            setError('Google sign-in failed');
            setLoading(false);
          }
        },
        error_callback: () => {
          setError('Google sign-in failed');
          setLoading(false);
        },
      });

      tokenClient.requestAccessToken();
    } catch {
      setError('Failed to initialize Google sign-in');
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-background to-muted px-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <CardTitle className="text-2xl">Welcome to Sunrei Admin</CardTitle>
          <CardDescription>
            Sign in with your Google account to access the admin dashboard
          </CardDescription>
        </CardHeader>
        <CardContent>
          {error && (
            <Alert variant="destructive" className="mb-4">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <Button
            onClick={handleGoogleSignIn}
            variant="outline"
            className="w-full"
            disabled={loading}
          >
            {loading ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Signing in with Google...
              </>
            ) : (
              <>
                <svg className="mr-2 h-4 w-4" viewBox="0 0 24 24">
                  <path
                    fill="currentColor"
                    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                  />
                  <path
                    fill="currentColor"
                    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                  />
                  <path
                    fill="currentColor"
                    d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                  />
                  <path
                    fill="currentColor"
                    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                  />
                </svg>
                Sign in with Google
              </>
            )}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
