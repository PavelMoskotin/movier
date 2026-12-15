import { useState } from 'react'
import './App.css'

const dataFiles = import.meta.glob('../data/[0-9][0-9][0-9][0-9].txt', {
  eager: true,
  query: '?raw',
  import: 'default',
})
const posters = import.meta.glob('../img/*.jpg', {
  eager: true,
  query: '?url',
  import: 'default',
})

function parseLine(line) {
  const fields = []
  let field = ''
  let quoted = false
  for (let i = 0; i < line.length; i++) {
    const char = line[i]
    if (char === '"') {
      if (quoted && line[i + 1] === '"') {
        field += '"'
        i++
      } else {
        quoted = !quoted
      }
    } else if (char === ',' && !quoted) {
      fields.push(field)
      field = ''
    } else {
      field += char
    }
  }
  fields.push(field)
  return fields
}

const years = Object.keys(dataFiles).map((path) => path.match(/(\d{4})\.txt$/)[1]).sort().reverse()
const moviesByYear = Object.fromEntries(years.map((year) => [
  year,
  dataFiles[`../data/${year}.txt`].split(/\r?\n/).map((line) => parseLine(line.trim()))
    .filter(([id]) => /^tt\d+$/.test(id))
    .map(([id, title, releaseYear, actors]) => ({
      id, title: title || id, releaseYear, actors, poster: posters[`../img/${id}.jpg`],
    })),
]))

function App() {
  const [selectedYear, setSelectedYear] = useState(years[0])
  const movies = moviesByYear[selectedYear] || []

  return (
    <main>
      <header>
        <p className="eyebrow">A personal collection</p>
        <h1>My movie list</h1>
        <p>Films, one year at a time.</p>
      </header>
      <nav aria-label="Years">
        {years.map((year) => (
          <button key={year} type="button" aria-pressed={year === selectedYear}
            onClick={() => setSelectedYear(year)}>{year}</button>
        ))}
      </nav>
      {movies.length ? (
        <section className="grid" aria-label={`Movies watched in ${selectedYear}`}>
          {movies.map((movie, index) => (
            <article className="movie" key={`${movie.id}-${index}`}>
              <a href={`https://www.imdb.com/title/${movie.id}/`} target="_blank" rel="noreferrer">
                {movie.poster
                  ? <img src={movie.poster} alt={`Poster for ${movie.title}`} />
                  : <div className="placeholder">No poster available</div>}
                <h2>{movie.title}</h2>
              </a>
              {movie.releaseYear && <p>{movie.releaseYear}</p>}
              {movie.actors && movie.actors !== 'N/A' && <p>{movie.actors}</p>}
            </article>
          ))}
        </section>
      ) : <p className="empty">{selectedYear ? 'No movies for this year yet.' : 'No movie lists yet.'}</p>}
    </main>
  )
}

export default App
