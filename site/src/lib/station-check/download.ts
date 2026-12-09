/** Save text as a file through the browser's own download. */
export function downloadText(fileName: string, text: string): void {
	const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
	const link = document.createElement('a');
	link.href = url;
	link.download = fileName;
	link.click();
	// Some browsers start the download after the click returns, so the address must outlive it.
	setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
