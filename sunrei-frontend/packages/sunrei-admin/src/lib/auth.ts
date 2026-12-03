import { config } from '@/lib/config';
import axios from 'axios';
import Cookies from 'js-cookie';

const COOKIE_EXPIRES = 7; // 일 단위

export interface User {
  id: string;
  email: string;
  name: string | null;
  role: string;
}

export class AdminForbiddenError extends Error {
  constructor() {
    super('Access denied. Admin only.');
    this.name = 'AdminForbiddenError';
  }
}

export const auth = {
  async loginWithGoogle(accessToken: string): Promise<User> {
    const response = await axios.post<{ token: string; user: User }>(
      `${config.api.baseUrl}/api/auth/google`,
      { accessToken },
    );

    const user = response.data.user;

    if (user.role.toUpperCase() !== 'ADMIN') {
      if (typeof window !== 'undefined') {
        window.location.href = '/forbidden';
      }
      throw new AdminForbiddenError();
    }

    Cookies.set(config.auth.tokenCookie, response.data.token, {
      expires: COOKIE_EXPIRES,
      sameSite: 'Lax',
      path: '/',
    });

    return user;
  },

  logout(): void {
    Cookies.remove(config.auth.tokenCookie, { path: '/' });
    window.location.href = '/login';
  },

  getToken(): string | null {
    if (typeof window !== 'undefined') {
      return Cookies.get(config.auth.tokenCookie) || null;
    }
    return null;
  },

  isAuthenticated(): boolean {
    return !!this.getToken();
  },
};
