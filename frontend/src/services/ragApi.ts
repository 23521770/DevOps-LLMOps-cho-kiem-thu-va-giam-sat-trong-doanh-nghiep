import { AskResponse, RuntimeVersion } from '../types/chat';

export async function askQuestion(question: string): Promise<AskResponse> {
  const response = await fetch('/api/ask', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ question }),
  });

  if (!response.ok) {
    let errorDetail = `Lỗi hệ thống (${response.status})`;
    try {
      const errJson = await response.json();
      if (errJson && errJson.detail) {
        errorDetail = errJson.detail;
      }
    } catch {
      // ignore JSON parse error
    }
    throw new Error(errorDetail);
  }

  return response.json();
}

export async function getRuntimeVersion(): Promise<RuntimeVersion | null> {
  try {
    const response = await fetch('/api/version');
    if (!response.ok) return null;
    return response.json();
  } catch (error) {
    console.error('Không thể lấy runtime version:', error);
    return null;
  }
}

export async function checkReadyHealth(): Promise<boolean> {
  try {
    const response = await fetch('/api/health/ready');
    return response.ok;
  } catch {
    return false;
  }
}
