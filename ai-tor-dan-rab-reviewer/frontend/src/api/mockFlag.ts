// Nilainya konstan saat build: di build produksi `false`, sehingga banner dan import mock terbuang.
export const MOCK_ACTIVE: boolean = import.meta.env.MODE === 'development' && import.meta.env.VITE_MOCK_API !== 'false'
