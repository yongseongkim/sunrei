import { Configuration, DefaultApi, SunreisApi } from '@/api/admin';
import { config } from '@/lib/config';
import axios from 'axios';
import Cookies from 'js-cookie';

export const axiosInstance = axios.create({
  baseURL: config.api.baseUrl,
});

axiosInstance.interceptors.request.use(
  (requestConfig) => {
    if (typeof window !== 'undefined') {
      const token = Cookies.get(config.auth.tokenCookie);
      if (token) {
        requestConfig.headers.Authorization = `Bearer ${token}`;
      }
    }
    return requestConfig;
  },
  (error) => Promise.reject(error),
);

axiosInstance.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && typeof window !== 'undefined') {
      Cookies.remove(config.auth.tokenCookie, { path: '/' });
      window.location.href = '/login';
    }
    return Promise.reject(error);
  },
);

const adminConfig = new Configuration({
  basePath: config.api.baseUrl,
});

export const adminApi = new DefaultApi(adminConfig, config.api.baseUrl, axiosInstance);
export const streetViewApi = new SunreisApi(adminConfig, config.api.baseUrl, axiosInstance);

export function getApiErrorMessage(error: unknown): string | null {
  if (!error || typeof error !== 'object') return null;
  if ('response' in error) {
    const response = (error as { response?: { data?: { message?: string; error?: string } } }).response;
    const msg = response?.data?.message || response?.data?.error;
    if (msg) return msg;
  }
  if (error instanceof Error && error.message) return error.message;
  return null;
}
