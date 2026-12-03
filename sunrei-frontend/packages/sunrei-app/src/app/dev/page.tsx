import { notFound } from 'next/navigation';
import { DevSandbox } from './DevSandbox';

export default function DevPage() {
  if (process.env.NODE_ENV !== 'development') {
    notFound();
  }
  return <DevSandbox />;
}
