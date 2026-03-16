const query = new URLSearchParams(window.location.search)
const tokenFromQuery = query.get('admin_token')
if (tokenFromQuery) {
  localStorage.setItem('adminToken', tokenFromQuery)
}

export async function apiGet<T>(path: string): Promise<T> {
  const token = localStorage.getItem('adminToken')
  const headers: Record<string, string> = {}
  if (token) {
    headers['X-Admin-Token'] = token
  }
  const response = await fetch(path, {
    headers,
    credentials: 'same-origin',
  })
  if (!response.ok) {
    throw new Error(await response.text())
  }
  return response.json() as Promise<T>
}
