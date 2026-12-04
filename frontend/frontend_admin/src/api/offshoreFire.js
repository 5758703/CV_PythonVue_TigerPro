import request from './request'

export const offshoreFireApi = {
  assets: () => request.get('/ai/offshore-fire/assets'),
  previewDegradation: (data) =>
    request.post('/ai/offshore-fire/preview-degradation', data, { timeout: 0 }),
  analyzeJson: (data) =>
    request.post('/ai/offshore-fire/analyze', data, { timeout: 0 }),
  analyzeUpload: (formData) =>
    request.post('/ai/offshore-fire/analyze', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 0,
    }),
  feedback: (data) => request.post('/ai/offshore-fire/feedback', data),
}
