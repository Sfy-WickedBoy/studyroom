import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Download, Minus, Plus, Scan } from 'lucide-react'
import type { PDFDocumentLoadingTask, PDFDocumentProxy, PDFPageProxy, RenderTask } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useStudy, type Material } from './data'
import { Modal, Spinner, Status } from './ui'
import './pdf-reader.css'

const assets = import.meta.env.DEV ? '/node_modules/pdfjs-dist/' : '/pdfjs/'

function Sheet({ pdf, page, zoom }: { pdf: PDFDocumentProxy; page: number; zoom: number }) {
  const pane = useRef<HTMLDivElement>(null)
  const surface = useRef<HTMLCanvasElement>(null)
  const [width, measure] = useState(0)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const target = pane.current!
    const observer = new ResizeObserver(([entry]) => measure(Math.floor(entry.contentRect.width)))
    observer.observe(target)
    return () => observer.disconnect()
  }, [])
  useEffect(() => {
    if (!width) return
    let active = true
    let render: RenderTask | undefined
    let sheet: PDFPageProxy | undefined
    const canvas = surface.current!
    const draw = async () => {
      const current = await pdf.getPage(page)
      if (!active) return
      sheet = current
      const base = current.getViewport({ scale: 1 })
      const cssWidth = Math.max(1, Math.floor(width * zoom))
      // Bound both sides and the total pixel cost for unusual page formats.
      const scale = Math.min(
        (cssWidth * Math.min(window.devicePixelRatio || 1, 2)) / base.width,
        6000 / Math.max(base.width, base.height),
        Math.sqrt(10_000_000 / (base.width * base.height)),
      )
      const viewport = current.getViewport({ scale })
      canvas.width = Math.max(1, Math.floor(viewport.width))
      canvas.height = Math.max(1, Math.floor(viewport.height))
      canvas.style.width = cssWidth + 'px'
      render = current.render({ canvas, viewport })
      await render.promise
    }
    setFailed(false)
    setLoading(true)
    draw()
      .catch(() => {
        if (active) setFailed(true)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
      render?.cancel()
      sheet?.cleanup()
    }
  }, [width, pdf, page, zoom])

  return (
    <div className="pdf-sheet" ref={pane} aria-busy={loading} tabIndex={0}>
      {loading && (
        <div className="pdf-loading">
          <Spinner />
          正在渲染第 {page} 页
        </div>
      )}
      {failed && <Status error>这一页无法显示，请下载原件查看。</Status>}
      <canvas ref={surface} hidden={failed || loading} aria-label={`PDF 第 ${page} 页`} />
    </div>
  )
}

export function PdfReader({ file, page = 1 }: { file: Material; page?: number }) {
  const { user } = useStudy()
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [error, fail] = useState('')
  const [current, setCurrent] = useState(page)
  const [zoom, setZoom] = useState(1)
  const uri = `/api/materials/${file.id}/download`

  useEffect(() => {
    let active = true
    let task: PDFDocumentLoadingTask | undefined
    const load = async () => {
      const reader = await import('pdfjs-dist')
      if (!active) return
      reader.GlobalWorkerOptions.workerSrc = workerUrl
      task = reader.getDocument({
        url: uri,
        httpHeaders: { 'X-Studyroom-User': user.id },
        disableAutoFetch: true,
        disableStream: true,
        rangeChunkSize: 256 * 1024,
        maxImageSize: 32_000_000,
        canvasMaxAreaInBytes: 32 * 1024 * 1024,
        useWasm: false,
        cMapUrl: assets + 'cmaps/',
        iccUrl: assets + 'iccs/',
        standardFontDataUrl: assets + 'standard_fonts/',
        wasmUrl: assets + 'wasm/',
      })
      const doc = await task.promise
      if (!active) return
      setCurrent(Math.max(1, Math.min(doc.numPages, page)))
      setPdf(doc)
    }
    load().catch(() => {
      if (active) fail('无法在浏览器中打开这份 PDF。请检查文件是否加密或已损坏，也可以下载原件查看。')
    })
    return () => {
      active = false
      void task?.destroy().catch(() => {})
    }
  }, [uri, page, user.id])

  return (
    <Modal title="PDF 原件" subtitle={file.name} wide>
      <div className="pdf-controls">
        {pdf && (
          <>
            <div>
              <button
                className="icon-button"
                aria-label="上一页"
                disabled={current <= 1}
                onClick={() => setCurrent(current - 1)}
              >
                <ChevronLeft />
              </button>
              <input
                key={current}
                type="number"
                aria-label="跳到页码"
                min={1}
                max={pdf.numPages}
                defaultValue={current}
                onFocus={(e) => e.currentTarget.select()}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur()
                }}
                onBlur={(e) => {
                  const value = e.currentTarget.valueAsNumber
                  if (Number.isInteger(value) && value >= 1 && value <= pdf.numPages) setCurrent(value)
                  else e.currentTarget.value = String(current)
                }}
              />
              <span aria-live="polite">/ {pdf.numPages}</span>
              <button
                className="icon-button"
                aria-label="下一页"
                disabled={current >= pdf.numPages}
                onClick={() => setCurrent(current + 1)}
              >
                <ChevronRight />
              </button>
            </div>
            <div>
              <button
                className="icon-button"
                aria-label="缩小"
                disabled={zoom <= 0.5}
                onClick={() => setZoom(zoom - 0.25)}
              >
                <Minus />
              </button>
              <button className="pdf-fit" aria-label="适合宽度" onClick={() => setZoom(1)}>
                <Scan size={15} />
                {Math.round(zoom * 100)}%
              </button>
              <button
                className="icon-button"
                aria-label="放大"
                disabled={zoom >= 3}
                onClick={() => setZoom(zoom + 0.25)}
              >
                <Plus />
              </button>
            </div>
          </>
        )}
        <a className="link-button" href={uri} download>
          <Download size={16} />
          下载原件
        </a>
      </div>
      {pdf ? (
        <Sheet key={current} pdf={pdf} page={current} zoom={zoom} />
      ) : (
        <div className="modal-body">
          {error ? (
            <Status error>{error}</Status>
          ) : (
            <div className="loading">
              <Spinner />
              正在读取 PDF…
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
