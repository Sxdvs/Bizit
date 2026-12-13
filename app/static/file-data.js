export function evidenceFileData(file) {
    return new Promise((resolve,reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',',2)[1]);
        reader.onerror = () => reject(Error('Не удалось прочитать файл.'));
        reader.readAsDataURL(file);
    });
}
