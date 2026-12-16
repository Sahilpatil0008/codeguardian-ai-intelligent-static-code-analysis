import { describe, it, expect, vi, beforeEach } from 'vitest'
import { scanRepositoryStream, cancelRepositoryScan } from './api.js'

function sseResponse(frames) {
  const body = frames.map((f) => `data: ${JSON.stringify(f)}\n\n`).join('')
  return new Response(body, { status: 200 })
}

beforeEach(() => {
  global.fetch = vi.fn()
})

/**
 * Regression test: scanRepositoryStream's SSE parser used to explicitly
 * SKIP `stage: "error"` events (`else if (evt.stage !== 'error') { onEvent(evt) }`
 * - silently discarding them instead of surfacing them). When a scan ended
 * with an error event and no "done" event (e.g. a 404 repo), `final` stayed
 * null and the UI fell through to the generic "Scan ended without a
 * result." fallback instead of the backend's real, readable message - this
 * is exactly the failure mode a manual QA pass against a bad URL caught.
 */
describe('scanRepositoryStream - error-stage SSE events', () => {
  it('throws the real structured error instead of falling through to the generic fallback', async () => {
    global.fetch.mockResolvedValue(sseResponse([
      { stage: 'validate', status: 'ok', message: 'Repository URL validated' },
      { stage: 'metadata', status: 'running', message: 'Fetching metadata' },
      {
        stage: 'error', success: false, error_type: 'NOT_FOUND',
        message: 'Repository not found or inaccessible.', retryable: false,
        hint: 'It may not exist, be private, or the URL is wrong.',
      },
    ]))

    const onEvent = vi.fn()
    await expect(scanRepositoryStream('https://github.com/x/y', 40, onEvent))
      .rejects.toMatchObject({
        message: 'Repository not found or inaccessible.',
        errorType: 'NOT_FOUND',
        retryable: false,
        hint: 'It may not exist, be private, or the URL is wrong.',
      })
  })

  it('still resolves normally when the stream ends with a real done event', async () => {
    global.fetch.mockResolvedValue(sseResponse([
      { stage: 'validate', status: 'ok' },
      { stage: 'done', data: { name: 'repo', files: [] } },
    ]))
    const result = await scanRepositoryStream('https://github.com/x/y', 40, vi.fn())
    expect(result).toEqual({ name: 'repo', files: [] })
  })
})

describe('scanRepositoryStream - request body', () => {
  it('sends include_tests and max_file_size_kb from the options argument', async () => {
    global.fetch.mockResolvedValue(sseResponse([{ stage: 'done', data: {} }]))
    await scanRepositoryStream('https://github.com/x/y', 40, vi.fn(), undefined,
      { includeTests: false, maxFileSizeKb: 500 })
    const body = JSON.parse(global.fetch.mock.calls[0][1].body)
    expect(body).toMatchObject({ include_tests: false, max_file_size_kb: 500 })
  })

  it('defaults include_tests to true and max_file_size_kb to null with no options', async () => {
    global.fetch.mockResolvedValue(sseResponse([{ stage: 'done', data: {} }]))
    await scanRepositoryStream('https://github.com/x/y', 40, vi.fn())
    const body = JSON.parse(global.fetch.mock.calls[0][1].body)
    expect(body).toMatchObject({ include_tests: true, max_file_size_kb: null })
  })
})

describe('cancelRepositoryScan', () => {
  it('posts the scan_id to /api/repository/cancel', async () => {
    global.fetch.mockResolvedValue(new Response(JSON.stringify({ success: true }), { status: 200 }))
    await cancelRepositoryScan('abc123')
    const [url, init] = global.fetch.mock.calls[0]
    expect(url).toContain('/api/repository/cancel')
    expect(JSON.parse(init.body)).toEqual({ scan_id: 'abc123' })
  })
})
